"""Offline proofs that the rendered starter honors delivery module contracts.

Bicep evaluates the vendored module guards at build time. Terraform plans the
canonical module variable declarations with no provider, backend or network.
"""

import json
from pathlib import Path
import re
import runpy
import shutil

from copier import Settings
import pytest
from tests.integration.starter import test_iac as starter_iac
from tests.integration.starter.rendering import Renders
import yaml

_ROOT = Path(__file__).resolve().parents[3]
_COMMIT = "1234567890abcdef1234567890abcdef12345678"  # pragma: allowlist secret - synthetic commit SHA
_CLOUD_STAGES = ("dev", "test", "staging", "prod")
_PROD_LIKE = frozenset({"staging", "prod"})
_RESOURCE_GROUP = (
    "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/app"
)
_SUBNET = (
    f"{_RESOURCE_GROUP}/providers/Microsoft.Network/virtualNetworks/vnet/subnets/apps"
)
_ACTION_GROUP = f"{_RESOURCE_GROUP}/providers/Microsoft.Insights/actionGroups/ops"
_APP = f"{_RESOURCE_GROUP}/providers/Microsoft.App/containerApps/sample-dev"
_GROUP_PLACEHOLDER = "REPLACE_WITH_ACTION_GROUP_ARM_ID"
_BICEP_SUBNET = "network!.outputs.appsSubnetResourceId"
_TERRAFORM_SUBNET = "module.network[0].apps_subnet_resource_id"


def _render(renders: Renders, destination: Path, iac: str, ci: str = "github") -> Path:
    # Every other answer keeps its default, including data=none.
    return renders.copy(
        {
            "project_name": "sample",
            "service": "api",
            "iac": iac,
            "kit_commit": _COMMIT,
            "ci": ci,
        },
        destination,
        settings=Settings(),
    )


def _match(pattern: str, text: str) -> re.Match[str]:
    match = re.search(pattern, text)
    assert match, f"Rendered text no longer matches {pattern!r}"
    return match


def _numbers(pattern: str, text: str) -> tuple[int, ...]:
    return tuple(int(group) for group in _match(pattern, text).groups())


def _destinations(params: str, pattern: str) -> list[str]:
    """Return the rendered alert destination lines with a real action group ID."""
    lines = re.findall(pattern, params.replace(_GROUP_PLACEHOLDER, _ACTION_GROUP))
    assert len(lines) == 3, lines
    return lines


def _assert_no_empty_string(block: str, comment: str, empty: str) -> None:
    """Fail when module arguments, ignoring whole-line comments, pass ``empty``."""
    code = re.sub(rf"(?m)^\s*{re.escape(comment)}.*$", "", block)
    # The modules take null for absent; an empty string is a malformed ID.
    assert empty not in code, code


@pytest.mark.parametrize("stage", _CLOUD_STAGES)
def test_bicep_default_composition_satisfies_module_guards(
    renders: Renders, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, stage: str
) -> None:
    root = _render(renders, tmp_path / "consumer", "bicep")
    starter_iac._fixture_vendor(root, monkeypatch)
    infra = root / "infra"
    main = (infra / "main.bicep").read_text(encoding="utf-8")
    for block in re.findall(r"(?ms)^module (?:foundation|notifications) .*?^\}$", main):
        _assert_no_empty_string(block, "//", "''")
    variables = re.findall(
        r"(?m)^var (?:prodLike|needsNetwork|prodMinReplicas|maxReplicas) = .+$", main
    )
    assert len(variables) == 4, variables
    availability = _match(r"(?ms)^    availability: (\{.*?^    \})$", main).group(1)
    assert availability.count(_BICEP_SUBNET) == 1
    internal = _match(r"(?m)^    internalEnvironment: (.+)$", main).group(1)
    public = _match(r"(?m)^    publicNetworkAccess: (.+)$", main).group(1)
    params = (infra / f"{stage}.bicepparam").read_text(encoding="utf-8")
    destinations = _destinations(
        params,
        r"(?m)^param ((?:alertEmailReceivers|alertActionGroupResourceId|alertsUnmonitored) = .+)$",
    )
    # Only the network module output is substituted; the rest is the rendered code.
    harness = "\n".join(
        [
            "using none",
            "import { requireAvailability, requireInternalEnvironment, requirePublicNetworkAccess } from './vendor/container-apps/environment.bicep'",
            "import { requireAlerts } from './main.bicep'",
            f"var stage = '{stage}'",
            *variables,
            *(f"var {line}" for line in destinations),
            "var availability = " + availability.replace(_BICEP_SUBNET, f"'{_SUBNET}'"),
            "param settings = requireAvailability(stage, availability)",
            f"param internal = requireInternalEnvironment({internal}, availability.infrastructureSubnetId, null)",
            f"param publicAccess = requirePublicNetworkAccess({public}, {internal}, null)",
            "param monitored = requireAlerts(stage, alertEmailReceivers, alertActionGroupResourceId, alertsUnmonitored) || alertsUnmonitored",
        ]
    )
    (infra / "contract.bicepparam").write_text(harness + "\n", encoding="utf-8")
    output = starter_iac._run(
        "bicep",
        infra,
        "build-params",
        "contract.bicepparam",
        "--no-restore",
        "--stdout",
    )
    parameters = json.loads(json.loads(output)["parametersJson"])["parameters"]
    prod_like = stage in _PROD_LIKE
    settings = parameters["settings"]["value"]
    assert settings.get("infrastructureSubnetId") == (_SUBNET if prod_like else None)
    assert parameters["internal"]["value"] is prod_like
    assert parameters["publicAccess"]["value"] == (
        "Disabled" if prod_like else "Enabled"
    )
    assert parameters["monitored"]["value"] is True


def _terraform_harness(infra: Path, harness: Path) -> int:
    """Write a provider-free root around the rendered expressions; return its run count."""
    main = (infra / "main.tf").read_text(encoding="utf-8")
    blocks = dict(
        re.findall(r'(?ms)^module "(foundation|notifications)" \{\n(.*?)^\}$', main)
    )
    for block in blocks.values():
        _assert_no_empty_string(block, "#", '""')
    locals_ = re.findall(
        r"(?m)^  (?:prod_like|needs_network|prod_min_replicas|max_replicas"
        r"|container_port|alert_action_group_id) += .+$",
        main,
    )
    assert len(locals_) == 6, locals_
    availability = _match(
        r"(?ms)^(  availability = \{.*?^  \})$", blocks["foundation"]
    ).group(1)
    assert availability.count(_TERRAFORM_SUBNET) == 1

    def lines(block: str, *names: str) -> str:
        return "\n".join(
            _match(rf"(?m)^(  {name} += .+)$", blocks[block]).group(1) for name in names
        )

    for module in ("container-apps", "container-apps-alerts"):
        (harness / module).mkdir(parents=True)
        shutil.copyfile(
            _ROOT / f"packages/delivery/infra/{module}/terraform/variables.tf",
            harness / module / "variables.tf",
        )
    shutil.copyfile(infra / "variables.tf", harness / "variables.tf")
    # Only the network module output and unrelated inputs are substituted.
    root = [
        "locals {",
        *locals_,
        "}",
        'module "foundation" {',
        '  source = "./container-apps"',
        "  resource_group_id = var.resource_group_id",
        '  location = "westeurope"',
        "  app_name = var.name_prefix",
        '  environment_name = "${var.name_prefix}-env"',
        "  container_image = var.container_image",
        lines(
            "foundation",
            "stage",
            "internal_environment",
            "public_network_access",
            "target_port",
        ),
        availability.replace(_TERRAFORM_SUBNET, json.dumps(_SUBNET)),
        "}",
        'module "notifications" {',
        '  source = "./container-apps-alerts"',
        "  resource_group_id = var.resource_group_id",
        "  name_prefix = var.name_prefix",
        f"  container_app_resource_id = {json.dumps(_APP)}",
        lines(
            "notifications",
            "stage",
            "email_receivers",
            "existing_action_group_resource_id",
            "unmonitored",
        ),
        "}",
    ]
    (harness / "main.tf").write_text("\n".join(root) + "\n", encoding="utf-8")
    (harness / "inputs.auto.tfvars.json").write_text(
        json.dumps(
            {
                "resource_group_id": _RESOURCE_GROUP,
                "name_prefix": "sample-dev",
                "registry_name": "sampleacr",
                "container_image": "sampleacr.azurecr.io/app@sha256:" + "a" * 64,
            }
        ),
        encoding="utf-8",
    )
    runs = []
    for stage in _CLOUD_STAGES:
        params = (infra / f"{stage}.tfvars").read_text(encoding="utf-8")
        settings = [
            _match(rf"(?m)^({name} += .+)$", params).group(1)
            for name in ("stage", "registry_sku")
        ]
        settings += _destinations(
            params,
            r"(?m)^((?:alerts_unmonitored|alert_email_receivers"
            r"|alert_action_group_resource_id) += .+)$",
        )
        assignments = "".join(f"    {line}\n" for line in settings)
        runs.append(
            f'run "{stage}" {{\n  command = plan\n  variables {{\n{assignments}  }}\n}}\n'
        )
    (harness / "contract.tftest.hcl").write_text("".join(runs), encoding="utf-8")
    return len(runs)


def test_terraform_default_composition_satisfies_module_variables(
    renders: Renders, tmp_path: Path
) -> None:
    infra = _render(renders, tmp_path / "consumer", "terraform") / "infra"
    harness = tmp_path / "harness"
    runs = _terraform_harness(infra, harness)
    # Local child modules only: init installs no provider or remote module.
    starter_iac._run("terraform", harness, "init", "-backend=false", "-input=false")
    starter_iac._run("terraform", harness, "validate", "-no-color")
    output = starter_iac._run("terraform", harness, "test", "-no-color")
    assert f"Success! {runs} passed, 0 failed." in output


def _registry_bounds(validator: Path) -> tuple[int, int]:
    """Return the validator's registry name bounds after proving its pattern uses them."""
    namespace = runpy.run_path(str(validator))
    low, high = namespace["_MIN_REGISTRY_NAME"], namespace["_MAX_REGISTRY_NAME"]
    pattern = namespace["_REGISTRY_NAME"]
    assert re.fullmatch(pattern, "a" * low)
    assert re.fullmatch(pattern, "a" * high)
    assert not re.fullmatch(pattern, "a" * (low - 1))
    assert not re.fullmatch(pattern, "a" * (high + 1))
    return low, high


def test_duplicated_operational_values_agree_across_rendered_files(
    renders: Renders, tmp_path: Path
) -> None:
    bicep = _render(renders, tmp_path / "bicep", "bicep")
    terraform = _render(renders, tmp_path / "terraform", "terraform")
    devops = _render(renders, tmp_path / "devops", "bicep", "azure-devops")
    main_bicep = (bicep / "infra/main.bicep").read_text(encoding="utf-8")
    main_tf = (terraform / "infra/main.tf").read_text(encoding="utf-8")
    dockerfile = (bicep / "Dockerfile").read_text(encoding="utf-8")
    compose = (bicep / "compose.yaml").read_text(encoding="utf-8")
    override = (bicep / "compose.override.yaml").read_text(encoding="utf-8")
    taskfile = yaml.safe_load((bicep / "Taskfile.yml").read_text(encoding="utf-8"))
    (launch,) = json.loads((bicep / ".vscode/launch.json").read_text(encoding="utf-8"))[
        "configurations"
    ]
    host, container = _numbers(
        r'"127\.0\.0\.1:\$\{LOCAL_APP_PORT:-(\d+)\}:(\d+)"', override
    )
    ports = {
        "Dockerfile EXPOSE": _numbers(r"(?m)^EXPOSE (\d+)$", dockerfile)[0],
        "Dockerfile CMD": _numbers(r'"--port", "(\d+)"', dockerfile)[0],
        "compose host default": host,
        "compose container": container,
        "compose healthcheck": _numbers(r"127\.0\.0\.1:(\d+)/health/live", compose)[0],
        "Bicep": _numbers(r"(?m)^var containerPort = (\d+)$", main_bicep)[0],
        "Terraform": _numbers(r"(?m)^  container_port += (\d+)$", main_tf)[0],
        "Taskfile": int(taskfile["tasks"]["start"]["vars"]["PORT"]),
        "launch.json": int(launch["args"][launch["args"].index("--port") + 1]),
    }
    assert len(set(ports.values())) == 1, ports

    for bicep_name, terraform_name in (
        ("prodMinReplicas", "prod_min_replicas"),
        ("maxReplicas", "max_replicas"),
        ("logRetentionDays", "log_retention_days"),
    ):
        assert _numbers(rf"(?m)^var {bicep_name} = (\d+)$", main_bicep) == _numbers(
            rf"(?m)^  {terraform_name} += (\d+)$", main_tf
        ), (bicep_name, terraform_name)

    shell_bounds = r"readonly name_min=(\d+) name_max=(\d+)\n"
    shell_pattern = r'login_server="\^\[a-z0-9\]\{\$\{name_min\},\$\{name_max\}\}'
    workflows = {
        "GitHub image workflow": bicep / ".github/workflows/image.yml",
        "Azure DevOps image pipeline": devops / ".azuredevops/pipelines/image.yml",
    }
    variables_tf = (terraform / "infra/variables.tf").read_text(encoding="utf-8")
    bounds = {
        **{
            name: _numbers(shell_bounds, path.read_text(encoding="utf-8"))
            for name, path in workflows.items()
        },
        "Bicep validator": _registry_bounds(bicep / "scripts/validate_environment.py"),
        "Terraform validator": _registry_bounds(
            terraform / "scripts/validate_environment.py"
        ),
        "Terraform variables": _numbers(
            r"registry_name_min_length = (\d+)\n\s*registry_name_max_length = (\d+)",
            variables_tf,
        ),
        "Bicep parameter": _numbers(
            r"(?m)^@minLength\((\d+)\)\n@maxLength\((\d+)\)\nparam registryName ",
            main_bicep,
        ),
    }
    assert len(set(bounds.values())) == 1, bounds
    for path in workflows.values():
        _match(shell_pattern, path.read_text(encoding="utf-8"))
    _match(
        r"local\.registry_name_min_length\},\$\{local\.registry_name_max_length\}",
        variables_tf,
    )
