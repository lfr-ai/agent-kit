"""Offline rendered-output contracts for the starter's cloud environments."""

import json
from pathlib import Path
import re
import runpy
import subprocess
import sys

from copier import Settings
import pytest
from tests.integration.starter import test_iac as starter_iac
from tests.integration.starter.rendering import Renders
import yaml

_COMMIT = "1234567890abcdef1234567890abcdef12345678"
_CLOUD_STAGES = ("dev", "test", "staging", "prod")
# Premium only where the registry is private; anything else is unreachable or rejected.
_REGISTRY_SKU_MISMATCHES = (("dev", "Premium"), ("prod", "Basic"))
_TIMEOUT = 120


@pytest.mark.parametrize("iac", ["bicep", "terraform"])
@pytest.mark.parametrize("stage", _CLOUD_STAGES)
def test_prebuild_alert_contract_is_checked_before_registry_lookup(
    renders: Renders, tmp_path: Path, iac: str, stage: str
) -> None:
    root = _render(renders, tmp_path / "consumer", iac)
    namespace = runpy.run_path(str(root / "scripts/validate_environment.py"))
    extension = "bicepparam" if iac == "bicep" else "tfvars"
    path = root / "infra" / f"{stage}.{extension}"
    text = (
        path.read_text(encoding="utf-8")
        .replace(
            "REPLACE_WITH_RESOURCE_GROUP_ARM_ID",
            "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/app",
        )
        .replace("REPLACE_WITH_NONOVERLAPPING_CIDR", "10.44.0.0/22")
    )
    # Remove all destination fields so defaults cannot accidentally count as opt-in.
    text = re.sub(
        r"(?m)^.*(?:alertsUnmonitored|alertEmailReceivers|alertActionGroupResourceId|"
        r"alerts_unmonitored|alert_email_receivers|alert_action_group_resource_id).*\n?",
        "",
        text,
    )
    prefix = "param " if iac == "bicep" else ""
    emails, group, unmonitored = (
        ("alertEmailReceivers", "alertActionGroupResourceId", "alertsUnmonitored")
        if iac == "bicep"
        else (
            "alert_email_receivers",
            "alert_action_group_resource_id",
            "alerts_unmonitored",
        )
    )
    quote = "'" if iac == "bicep" else '"'
    invalid = (
        "",
        f"{prefix}{emails} = [{quote}invalid{quote}]\n",
        f"{prefix}{group} = {quote}https://example.invalid/receiver{quote}\n",
        (
            f"{prefix}{emails} = [{quote}ops@example.com{quote}]\n"
            f"{prefix}{unmonitored} = true\n"
        ),
        f"{prefix}{unmonitored} = false || true\n",
    )
    if stage in {"staging", "prod"}:
        invalid += (f"{prefix}{unmonitored} = true\n",)
    for value in invalid:
        path.write_text(text + value, encoding="utf-8")
        with pytest.raises(
            ValueError,
            match=r"exactly one|email addresses|action group ARM ID|literal|monitored",
        ):
            namespace["registry_server"](stage, root)
    path.write_text(
        text + f"{prefix}{emails} = [{quote}ops@example.com{quote}]\n",
        encoding="utf-8",
    )
    assert namespace["registry_server"](stage, root).endswith(".azurecr.io")


@pytest.mark.parametrize("iac", ["bicep", "terraform"])
@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("registry_sku", '"Premium"'),
        ("image_push_principal_id", '"azure-image-dev"'),
        ("name_prefix", '"INVALID"'),
        ("network_address_prefix", '"10.44.1.1/22"'),
        ("environment_variables", '{ azure_client_id = "override" }'),
        ("environment_variables", '{ APP_POSTGRES_HOST = "override" }'),
        ("environment_variables", '{ APP_AI_API_KEY = "override" }'),
        ("environment_variables", '{ APP_ENVIRONMENT = "local" }'),
        ("environment_variables", '{ OTEL_SERVICE_NAME = "override" }'),
        ("unknown_setting", "true"),
        ("alerts_unmonitored", "true\n{declaration} = true"),
    ],
)
def test_prebuild_rejects_invalid_settings_and_owned_collisions(
    renders: Renders, tmp_path: Path, iac: str, field: str, value: str
) -> None:
    root = _render(renders, tmp_path / "consumer", iac, "postgresql", "text")
    namespace = runpy.run_path(str(root / "scripts/validate_environment.py"))
    extension = "bicepparam" if iac == "bicep" else "tfvars"
    path = root / "infra" / f"dev.{extension}"
    # These are synthetic local inputs, never deployed.
    replacements = {
        "REPLACE_WITH_RESOURCE_GROUP_ARM_ID": "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/app",
        "REPLACE_WITH_NONOVERLAPPING_CIDR": "10.44.0.0/22",
        "REPLACE_WITH_ENTRA_ADMIN_OBJECT_ID": "11111111-1111-1111-1111-111111111111",
        "REPLACE_WITH_ENTRA_ADMIN_DISPLAY_NAME": "database-admins",
        "REPLACE_WITH_REGIONAL_MODEL": "synthetic-model",
        "REPLACE_WITH_PINNED_MODEL_VERSION": "2026-01-01",
        "REPLACE_WITH_DEPLOYMENT_SKU": "GlobalStandard",
    }
    text = path.read_text(encoding="utf-8")
    for placeholder, literal in replacements.items():
        text = text.replace(placeholder, literal)
    path.write_text(text, encoding="utf-8")
    namespace["validate"]("dev", root)
    if iac == "bicep":
        field = re.sub(r"_([a-z])", lambda match: match[1].upper(), field)
        value = value.replace('"', "'").replace(" = ", ": ")
        declaration = f"param {field}"
    else:
        declaration = field
    text = re.sub(rf"(?m)^{declaration}\s*=.*\n", "", text)
    value = value.replace("{declaration}", declaration)
    path.write_text(f"{text}\n{declaration} = {value}\n", encoding="utf-8")
    with pytest.raises(
        ValueError,
        match=r"SKU|Image push principal|name prefix|host bits|provisioner-owned|Key Vault|Unknown|Duplicate|syntax|camelCase",
    ):
        namespace["validate"]("dev", root)


def _render(
    renders: Renders,
    destination: Path,
    iac: str,
    data: str = "none",
    ai_service: str = "none",
    auth: str = "none",
) -> Path:
    return renders.copy(
        {
            "project_name": "sample",
            "service": "api",
            "iac": iac,
            "kit_commit": _COMMIT,
            "data": data,
            "ai_service": ai_service,
            "auth": auth,
        },
        destination,
        settings=Settings(),
    )


@pytest.mark.parametrize("iac", ["bicep", "terraform"])
def test_prebuild_requires_entra_bearer_trust_settings_before_the_image_build(
    renders: Renders, tmp_path: Path, iac: str
) -> None:
    root = _render(renders, tmp_path / "consumer", iac, auth="entra-bearer")
    namespace = runpy.run_path(str(root / "scripts/validate_environment.py"))
    bicep = iac == "bicep"
    path = root / "infra" / f"dev.{'bicepparam' if bicep else 'tfvars'}"
    empty = "param environmentVariables = {}" if bicep else "environment_variables = {}"
    text = path.read_text(encoding="utf-8").replace(
        "REPLACE_WITH_RESOURCE_GROUP_ARM_ID",
        "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/app",
    )
    assert empty in text

    def settings(*, key_vault_variable: str | None = None, **values: str) -> None:
        path.write_text(
            _with_settings(
                text, bicep=bicep, values=values, key_vault_variable=key_vault_variable
            ),
            encoding="utf-8",
        )

    def validate() -> None:
        namespace["validate"]("dev", root)

    # Synthetic local trust values, never deployed.
    trust = {
        "APP_AUTH_TENANT_ID": "11111111-1111-4111-8111-111111111111",
        "APP_AUTH_CLIENT_ID": "22222222-2222-4222-8222-222222222222",
        "APP_AUTH_AUDIENCE": "api://synthetic",
        "APP_AUTH_ORIGIN": "https://local.example",
    }
    settings()
    with pytest.raises(
        ValueError, match="Set Entra bearer settings: APP_AUTH_AUDIENCE"
    ):
        validate()
    for missing in ({}, {"APP_AUTH_SCOPES": "[]", "APP_AUTH_ROLES": "[]"}):
        settings(**trust, **missing)
        with pytest.raises(ValueError, match="must specify permissions"):
            validate()
    # The app parses every present list, so valid scopes cannot hide broken roles.
    for invalid in ('[" "]', "admin", "", "[1]", '{"read": 1}'):
        settings(**trust, APP_AUTH_SCOPES='["read"]', APP_AUTH_ROLES=invalid)
        with pytest.raises(ValueError, match="APP_AUTH_ROLES must be a JSON array"):
            validate()
    for name in ("APP_AUTH_SCOPES", "APP_AUTH_ROLES"):
        settings(**trust, **{name: '["read"]'})
        validate()
    settings(**trust, APP_AUTH_SCOPES='["read"]', APP_AUTH_ROLES="[]")
    validate()
    # Key Vault values are checked by the app at startup, not before the build.
    settings(**trust, key_vault_variable="APP_AUTH_ROLES")
    validate()


def _with_settings(
    text: str, *, bicep: bool, values: dict[str, str], key_vault_variable: str | None
) -> str:
    """Return stage parameters with literal settings and an optional secret reference."""
    empty = "param environmentVariables = {}" if bicep else "environment_variables = {}"
    body = "".join(
        f"  {name}: '{value}'\n" if bicep else f"  {name} = {json.dumps(value)}\n"
        for name, value in values.items()
    )
    updated = text.replace(empty, empty[:-1] + "\n" + body + "}")
    if key_vault_variable is None:
        return updated
    url = "https://example.vault.azure.net/secrets/permissions"
    reference = (
        f"{{ name: 'permissions', environmentVariable: '{key_vault_variable}', "
        f"keyVaultUrl: '{url}' }}"
        if bicep
        else f'{{ name = "permissions", environment_variable = "{key_vault_variable}", '
        f'key_vault_url = "{url}" }}'
    )
    updated, count = re.subn(
        r"(?m)^((?:param secretReferences|secret_references)\s*=\s*)\[\]$",
        lambda match: f"{match[1]}[{reference}]",
        updated,
    )
    assert count == 1
    return updated


@pytest.mark.parametrize("iac", ["bicep", "terraform"])
@pytest.mark.parametrize("name", ["APP_SECRET_KEY", "PASSWORD"])
@pytest.mark.parametrize(
    "secret_reference", [False, True], ids=["literal", "key-vault"]
)
def test_prebuild_credentials_require_key_vault_references(
    renders: Renders, tmp_path: Path, iac: str, name: str, secret_reference: bool
) -> None:
    root = _render(renders, tmp_path / "consumer", iac)
    namespace = runpy.run_path(str(root / "scripts/validate_environment.py"))
    bicep = iac == "bicep"
    path = root / "infra" / f"dev.{'bicepparam' if bicep else 'tfvars'}"
    text = path.read_text(encoding="utf-8").replace(
        "REPLACE_WITH_RESOURCE_GROUP_ARM_ID",
        "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/app",
    )
    path.write_text(
        _with_settings(
            text,
            bicep=bicep,
            values={} if secret_reference else {name: "synthetic"},
            key_vault_variable=name if secret_reference else None,
        ),
        encoding="utf-8",
    )
    if secret_reference:
        assert namespace["validate"]("dev", root) is None
    else:
        with pytest.raises(ValueError, match="Key Vault") as raised:
            namespace["validate"]("dev", root)
        assert "synthetic" not in str(raised.value), "Do not echo credential values"


@pytest.mark.parametrize("iac", ["bicep", "terraform"])
def test_generated_preflight_scripts_pass_consumer_lint(
    renders: Renders, tmp_path: Path, iac: str
) -> None:
    root = _render(
        renders, tmp_path / "consumer", iac, "postgresql", "text", "entra-bearer"
    )
    for arguments in (("format", "--check"), ("check",)):
        result = subprocess.run(  # noqa: S603 - installed Ruff, generated offline fixture
            [sys.executable, "-m", "ruff", *arguments, "scripts"],
            cwd=root,
            capture_output=True,
            text=True,
            check=False,
            timeout=_TIMEOUT,
        )
        assert result.returncode == 0, result.stdout + result.stderr


def _consumer_typecheck(root: Path, *paths: str) -> subprocess.CompletedProcess[str]:
    """Run installed ty with consumer defaults, borrowing only our interpreter."""
    return subprocess.run(  # noqa: S603 - installed checker and isolated offline render
        [
            sys.executable,
            "-m",
            "ty",
            "check",
            "--python",
            sys.executable,
            "--project",
            str(root),
            "--output-format",
            "concise",
            *paths,
        ],
        cwd=root,
        capture_output=True,
        text=True,
        check=False,
        timeout=_TIMEOUT,
    )


@pytest.mark.parametrize("iac", ["bicep", "terraform"])
def test_generated_preflight_passes_consumer_typecheck(
    renders: Renders, tmp_path: Path, iac: str
) -> None:
    root = _render(renders, tmp_path / "consumer", iac)
    result = _consumer_typecheck(root, "scripts/validate_environment.py")
    assert result.returncode == 0, (
        f"{iac} preflight must pass ty without suppressions:\n"
        + result.stdout
        + result.stderr
    )


@pytest.mark.parametrize(
    ("framework", "ai_service"),
    [("django", "none"), ("fastapi", "none"), ("fastapi", "text")],
    ids=["django", "fastapi", "fastapi-text"],
)
def test_generated_python_default_typecheck_passes(
    renders: Renders, tmp_path: Path, framework: str, ai_service: str
) -> None:
    root = renders.copy(
        {
            "project_name": "sample",
            "service": "api",
            "framework": framework,
            "ai_service": ai_service,
            "telemetry": "none",
            "kit_commit": _COMMIT,
        },
        tmp_path / "consumer",
        settings=Settings(),
    )
    # No positional paths: exercise the scope the generated typecheck task must use.
    result = _consumer_typecheck(root)
    assert result.returncode == 0, (
        f"{framework} default project scope must be type-correct:\n"
        + result.stdout
        + result.stderr
    )


@pytest.mark.parametrize("framework", ["django", "fastapi"])
def test_generated_python_default_typecheck_rejects_invalid_assignments(
    renders: Renders, tmp_path: Path, framework: str
) -> None:
    root = renders.copy(
        {
            "project_name": "sample",
            "service": "api",
            "framework": framework,
            "kit_commit": _COMMIT,
        },
        tmp_path / "consumer",
        settings=Settings(),
    )
    probes = [
        root / directory / "qualification_probe.py"
        for directory in ("src/app", "tests", "scripts")
    ]
    for probe in probes:
        probe.write_text('count: int = "not an integer"\n', encoding="utf-8")
    result = _consumer_typecheck(root)
    diagnostics = (result.stdout + result.stderr).replace("\\", "/")
    assert result.returncode == 1, (
        f"Invalid assignments must fail the default project gate:\n{diagnostics}"
    )
    for probe in probes:
        relative = probe.relative_to(root).as_posix()
        assert re.search(
            rf"{re.escape(relative)}:1:\d+: error\[invalid-assignment\]",
            diagnostics,
        ), (
            f"Default ty scope missed the invalid assignment in {relative}:\n{diagnostics}"
        )


@pytest.mark.parametrize("stage", _CLOUD_STAGES)
@pytest.mark.parametrize(
    ("iac", "extension", "declaration"),
    [
        ("bicep", "bicepparam", r"param\s+stage\s*=\s*'([^']+)'"),
        ("terraform", "tfvars", r'stage\s*=\s*"([^"]+)"'),
    ],
    ids=["bicep", "terraform"],
)
def test_each_cloud_environment_has_parameters_with_its_stage(
    renders: Renders,
    tmp_path: Path,
    iac: str,
    extension: str,
    declaration: str,
    stage: str,
) -> None:
    root = _render(renders, tmp_path / "consumer", iac)
    parameters = root / "infra" / f"{stage}.{extension}"
    assert parameters.is_file(), f"{iac} must generate infra/{parameters.name}"
    stages = re.findall(
        rf"(?m)^[ \t]*{declaration}[ \t]*(?://[^\n]*|#[^\n]*)?$",
        parameters.read_text(encoding="utf-8"),
    )
    assert stages == [stage], (
        f"infra/{parameters.name} must explicitly set stage={stage!r}; got {stages}"
    )
    # Bicep's fail() only runs at deployment, so pin the shipped registry SKU here.
    skus = re.findall(
        r"(?m)^[ \t]*(?:param\s+)?registry_?[sS]ku\s*=\s*['\"](\w+)['\"]",
        parameters.read_text(encoding="utf-8"),
    )
    expected = "Premium" if stage in {"staging", "prod"} else "Basic"
    assert skus == [expected], (
        f"infra/{parameters.name} must set the registry SKU to {expected}; got {skus}"
    )


def test_iac_none_keeps_compose_without_cloud_infrastructure(
    renders: Renders, tmp_path: Path
) -> None:
    root = _render(renders, tmp_path / "consumer", "none")
    assert (root / "compose.yaml").is_file(), "Local Compose must remain available"
    assert not (root / "infra").exists(), "iac=none must not emit infrastructure"
    assert not (root / ".github/workflows/deploy.yml").exists(), (
        "iac=none must not emit an Azure deployment workflow"
    )


@pytest.mark.parametrize("iac", ["bicep", "terraform"])
def test_deploy_dispatch_offers_all_cloud_environments_but_not_local(
    renders: Renders, tmp_path: Path, iac: str
) -> None:
    root = _render(renders, tmp_path / "consumer", iac)
    deploy = yaml.load(
        (root / ".github/workflows/deploy.yml").read_text(encoding="utf-8"),
        Loader=yaml.BaseLoader,
    )
    inputs = deploy["on"]["workflow_dispatch"]["inputs"]
    assert "environment" in inputs, f"{iac} deploy must offer an environment selector"
    environment = inputs["environment"]
    assert environment.get("type") == "choice", (
        f"{iac} deploy environment must be a choice input"
    )
    assert sorted(environment.get("options", [])) == sorted(_CLOUD_STAGES), (
        f"{iac} deploy must offer exactly dev/test/staging/prod, never local"
    )
    jobs = deploy["jobs"]
    assert jobs["image"]["needs"] == ["checks", "intent"]
    assert "validate_environment.py" in str(jobs["intent"])
    assert jobs["deploy"]["with"]["environment"] == "${{ inputs.environment }}"
    assert jobs["deploy"]["with"]["runs-on"] == "${{ inputs.runs-on }}"


@pytest.mark.parametrize("iac", ["bicep", "terraform"])
def test_dispatch_stage_guard_rejects_mismatch_duplicate_local_and_placeholders(
    renders: Renders, tmp_path: Path, iac: str
) -> None:
    root = _render(renders, tmp_path / "consumer", iac)
    namespace = runpy.run_path(str(root / "scripts/validate_environment.py"))
    validate = namespace["validate"]
    extension = "bicepparam" if iac == "bicep" else "tfvars"
    declaration = "param stage = 'dev'" if iac == "bicep" else 'stage = "dev"'
    path = root / "infra" / f"dev.{extension}"
    original = path.read_text(encoding="utf-8").replace(
        "REPLACE_WITH_RESOURCE_GROUP_ARM_ID",
        "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/app",
    )
    path.write_text(original, encoding="utf-8")
    validate("dev", root)
    with pytest.raises(ValueError, match="local uses Compose"):
        validate("local", root)
    for text in (
        declaration.replace("dev", "test"),
        declaration + "\n" + declaration,
        declaration.replace("'dev'", "'dev' + ''").replace('"dev"', '"${local.stage}"'),
        "/*\n" + declaration + "\n*/",
    ):
        path.write_text(text + "\n", encoding="utf-8")
        with pytest.raises(ValueError, match="stage must"):
            validate("dev", root)
    path.write_text(declaration + "\n# REPLACE_WITH_CONFIG\n", encoding="utf-8")
    with pytest.raises(ValueError, match="Complete caller-owned"):
        validate("dev", root)


_NOT_DEV = "[not(equals(parameters('stage'), 'dev'))]"
_PROD_LIKE = "[variables('prodLike')]"


def _assert_bicep_topology(compiled: str, data: str, ai_service: str) -> None:
    """Assert compiled per-stage network rules, independent of parameter files."""
    arm = json.loads(compiled)
    variables, resources = arm["variables"], arm["resources"]
    assert variables["prodLike"] == (
        "[contains(createArray('staging', 'prod'), parameters('stage'))]"
    )
    if data == "postgresql":
        assert variables["needsNetwork"] is True
    else:
        assert variables["needsNetwork"] == (
            _NOT_DEV if ai_service == "text" else _PROD_LIKE
        )
    assert resources["network"]["condition"] == "[variables('needsNetwork')]"
    zones = resources["network"]["properties"]["parameters"]["privateDnsZones"]
    if ai_service == "text":
        assert variables["privateAi"] == _NOT_DEV
        assert (
            "if(variables('privateAi'), createArray('cognitiveServices', 'openai', "
            "'aiServices'), createArray())"
        ) in zones["value"]
        ai = resources["aiService"]["properties"]["parameters"]
        assert ai["privateEndpoint"].startswith(
            "[if(variables('privateAi'), createObject("
        )
        assert "privateEndpointSubnetResourceId" in ai["privateEndpoint"]
        # Dev has no private endpoint, so it must opt in to the Entra-only public endpoint.
        for opt_in in ("allowPublicNetworkAccess", "allowAllPublicClients"):
            assert ai[opt_in]["value"] == "[not(variables('privateAi'))]", opt_in
    else:
        assert "privateAi" not in variables
        assert "aiServices" not in zones["value"]
    # The default ACR registry is private wherever the app environment is internal.
    assert variables["acrZones"] == (
        "[if(variables('prodLike'), createArray('containerRegistry'), createArray())]"
    )
    assert "variables('acrZones')" in zones["value"]
    registry = resources["registry"]["properties"]["parameters"]
    assert registry["privateEndpoint"].startswith(
        "[if(variables('prodLike'), createObject("
    )
    # A Premium registry outside staging and prod would deny public pulls.
    assert variables["checkedRegistrySku"].startswith(
        "[if(equals(variables('prodLike'), equals(parameters('registrySku'), "
        "'Premium')), parameters('registrySku'), fail("
    )
    assert registry["sku"] == {"value": "[variables('checkedRegistrySku')]"}
    foundation = resources["foundation"]["properties"]["parameters"]
    assert foundation["internalEnvironment"] == {"value": _PROD_LIKE}
    assert foundation["publicNetworkAccess"] == (
        "[if(variables('prodLike'), createObject('value', 'Disabled'), "
        "createObject('value', 'Enabled'))]"
    )


@pytest.mark.parametrize("iac", ["bicep", "terraform"])
@pytest.mark.parametrize(
    ("data", "ai_service"),
    [
        ("none", "none"),
        ("postgresql", "none"),
        ("none", "text"),
        ("postgresql", "text"),
    ],
)
def test_selected_service_composition_and_offline_native_sources(
    renders: Renders,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    iac: str,
    data: str,
    ai_service: str,
) -> None:
    root = _render(renders, tmp_path / "consumer", iac, data, ai_service)
    infra = root / "infra"
    main = (infra / ("main.bicep" if iac == "bicep" else "main.tf")).read_text(
        encoding="utf-8"
    )
    assert ("/postgresql/" in main) == (data == "postgresql")
    assert ("/ai-foundry/" in main) == (ai_service == "text")
    assert "/managed-redis/" not in main
    assert ("APP_POSTGRES_HOST" in main) == (data == "postgresql")
    assert ("APP_AI_API_BASE" in main) == (ai_service == "text")
    assert "APP_REDIS_ENTRA_AUTHENTICATION" not in main
    if iac == "bicep":
        starter_iac._fixture_vendor(root, monkeypatch)
        starter_iac._run("bicep", infra, "lint", "main.bicep", "--no-restore")
        compiled = starter_iac._run(
            "bicep", infra, "build", "main.bicep", "--no-restore", "--stdout"
        )
        for stage in _CLOUD_STAGES:
            starter_iac._run(
                "bicep",
                infra,
                "build-params",
                f"{stage}.bicepparam",
                "--no-restore",
                "--stdout",
            )
        _assert_bicep_topology(compiled, data, ai_service)
        assert "APP_ENVIRONMENT: stage" in main
        assert "appsSubnetResourceId" in main
        assert "requireUserEnvironment" in main
    else:
        starter_iac._run("terraform", infra, "fmt", "-check", "-recursive", "-diff")
        assert 'prod_like     = contains(["staging", "prod"], var.stage)' in main
        assert "internal_environment  = local.prod_like" in main
        assert "APP_ENVIRONMENT = var.stage" in main
        assert "apps_subnet_resource_id" in main
        if ai_service == "text":
            for opt_in in ("allow_public_network_access", "allow_all_public_clients"):
                assert re.search(rf"(?m)^\s*{opt_in}\s*=\s*!local\.ai_private$", main)
        for variable in ("runtime_identity_id", "telemetry_workspace_id"):
            value = re.search(rf"(?m)^\s*{variable}\s*=\s*(.+)$", main)
            assert value
            assert "var.resource_group_id" in value.group(1)
            assert ".id" not in value.group(1)


@pytest.mark.parametrize("iac", ["bicep", "terraform"])
def test_cloud_redis_fails_explicitly_without_key_fallback(
    renders: Renders, iac: str
) -> None:
    for selected in ({}, {"data": "postgresql", "ai_service": "text"}):
        with pytest.raises(ValueError, match="Azure Redis Entra runtime"):
            renders.shared(
                {
                    "service": "api",
                    "iac": iac,
                    "cache": "redis",
                    "kit_commit": _COMMIT,
                    **selected,
                },
                settings=Settings(),
            )


def test_ai_guidance_does_not_provision_ai(renders: Renders) -> None:
    root = renders.shared(
        {"service": "api", "iac": "bicep", "ai": True, "kit_commit": _COMMIT},
        settings=Settings(),
    )
    main = (root / "infra/main.bicep").read_text(encoding="utf-8")
    assert "/ai-foundry/" not in main
    assert "APP_AI_API_BASE" not in main


def test_bicep_provisioner_owned_names_reject_both_user_maps(
    renders: Renders, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = _render(renders, tmp_path / "consumer", "bicep")
    starter_iac._fixture_vendor(root, monkeypatch)
    infra = root / "infra"
    cases = (
        ("{ EXTRA: 'value' }", "[]", True),
        ("{ app_environment: 'local' }", "[]", False),
        ("{}", "['APP_ENVIRONMENT']", False),
        ("{ APP_POSTGRES_HOST: 'override' }", "[]", False),
        ("{}", "['app_ai_api_base']", False),
    )
    for values, secrets, accepted in cases:
        result, _ = starter_iac._snapshot(
            infra,
            "collision",
            "import { requireUserEnvironment } from './main.bicep'\n",
            {
                "checked": f"requireUserEnvironment({values}, {secrets}, "
                "['APP_ENVIRONMENT', 'APP_POSTGRES_HOST', 'APP_AI_API_BASE'])"
            },
        )
        assert (result.returncode == 0) is accepted, result.stderr
        if not accepted:
            assert "The template variable 'checked' is not valid: " in result.stderr
            assert "collide with provisioner-owned settings" in result.stderr


def test_bicep_root_accepts_staging_and_rejects_local(
    renders: Renders, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = _render(renders, tmp_path / "consumer", "bicep")
    starter_iac._fixture_vendor(root, monkeypatch)
    infra = root / "infra"
    for stage in ("staging", "local"):
        (infra / "stage-check.bicepparam").write_text(
            "using './main.bicep'\n"
            f"param stage = '{stage}'\nparam namePrefix = 'sample'\n"
            "param registryName = 'sampleacr'\nparam registrySku = 'Premium'\n"
            f"param containerImage = 'sampleacr.azurecr.io/app@sha256:{'a' * 64}'\n",
            encoding="utf-8",
        )
        result = subprocess.run(  # noqa: S603 - installed compiler and synthetic offline parameters
            [
                starter_iac._tool("bicep"),
                "build-params",
                "stage-check.bicepparam",
                "--no-restore",
                "--stdout",
            ],
            cwd=infra,
            capture_output=True,
            text=True,
            check=False,
            timeout=_TIMEOUT,
        )
        assert (result.returncode == 0) is (stage == "staging"), result.stderr
        if stage == "local":
            assert "stage" in result.stderr


def _stage_plan(stage: str, data: str, ai_service: str) -> str:
    """Return one first-plan run asserting the stage's selected private topology."""
    prod_like = stage in {"staging", "prod"}
    private_ai = ai_service == "text" and stage != "dev"
    network = data == "postgresql" or private_ai or prod_like
    zones = sorted(
        (["postgresql"] if data == "postgresql" else [])
        + (["cognitiveServices", "openai", "aiServices"] if private_ai else [])
        + (["containerRegistry"] if prod_like else [])
    )
    zone_keys = 'join(",", sort(keys(module.network[0].private_dns_zone_resource_ids)))'
    checks = [
        (
            f'local.app_environment.APP_ENVIRONMENT == "{stage}"',
            "The application must receive the selected environment.",
        ),
        (
            f"length(module.network) == {int(network)}",
            "The network must exist exactly when a private service needs it.",
        ),
        (
            f"local.prod_like == {str(prod_like).lower()}",
            "Staging must rehearse production isolation.",
        ),
        (
            f"length(azapi_resource.telemetry_lock) == {int(prod_like)}",
            "Production-like stages must lock the stack-owned log workspace.",
        ),
    ]
    if network:
        checks.append(
            (
                f'{zone_keys} == "{",".join(zones)}"',
                "Private DNS zones must match the stage's private services.",
            )
        )
    if data == "postgresql":
        checks.append(
            (
                'local.app_environment.APP_POSTGRES_ENTRA_AUTHENTICATION == "true"',
                "Provisioned PostgreSQL must use keyless authentication.",
            )
        )
    if ai_service == "text":
        checks += [
            (
                f"local.ai_private == {str(private_ai).lower()}",
                "AI must stay private outside dev.",
            ),
            (
                'local.app_environment.APP_AI_ENTRA_AUTHENTICATION == "true"',
                "Provisioned AI must use keyless authentication.",
            ),
        ]
    asserts = "".join(
        f"  assert {{\n    condition     = {condition}\n"
        f'    error_message = "{message}"\n  }}\n'
        for condition, message in checks
    )
    # The private endpoint used in staging and prod needs a Premium registry.
    sku = '\n    registry_sku = "Premium"' if prod_like else ""
    return (
        f'run "{stage}_empty_state" {{\n  command = plan\n'
        f'  variables {{\n    stage = "{stage}"{sku}\n  }}\n{asserts}}}\n'
    )


@pytest.mark.parametrize(
    ("data", "ai_service"),
    [
        ("none", "none"),
        ("postgresql", "none"),
        ("none", "text"),
        ("postgresql", "text"),
    ],
)
def test_terraform_service_matrix_first_plans_all_stages_offline(
    renders: Renders, tmp_path: Path, data: str, ai_service: str
) -> None:
    root = _render(renders, tmp_path / "consumer", "terraform", data, ai_service)
    group = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/app"
    variables: dict[str, object] = {
        "resource_group_id": group,
        "name_prefix": "sample",
        "registry_name": "sampleacr",
        # Public dev and test registries; prod-like runs override it with Premium.
        "registry_sku": "Basic",
        # The separate image identity, never the deploying principal, gets AcrPush.
        "image_push_principal_id": "55555555-5555-4555-8555-555555555555",
        "container_image": "sampleacr.azurecr.io/app@sha256:" + "a" * 64,
        "network_address_prefix": "10.44.0.0/22",
        "alert_action_group_resource_id": (
            f"{group}/providers/Microsoft.Insights/actionGroups/operations"
        ),
    }
    if data == "postgresql":
        variables["postgres_administrator"] = {
            "object_id": "11111111-1111-1111-1111-111111111111",
            "name": "database-admins",
            "type": "Group",
        }
    if ai_service == "text":
        variables["ai_deployment"] = {
            "name": "text",
            "model": "synthetic-model",
            "version": "2026-01-01",
            "sku": "GlobalStandard",
            "capacity": 1,
        }
    assignments = "\n".join(
        f"  {name} = {json.dumps(value)}" for name, value in variables.items()
    )
    # Data sources are read at plan time: the identity lookup needs a client ID and
    # delivery modules (Key Vault, PostgreSQL) read the client tenant.
    mock = (
        'mock_provider "azapi" {\n'
        '  mock_data "azapi_resource" {\n'
        '    defaults = {\n      location = "westeurope"\n'
        '      output = { properties = { clientId = "22222222-2222-2222-2222-222222222222" } }\n'
        "    }\n  }\n"
        '  mock_data "azapi_client_config" {\n'
        '    defaults = { object_id = "33333333-3333-3333-3333-333333333333" }\n'
        "  }\n}\n"
    )
    tests = [
        mock,
        f"variables {{\n{assignments}\n}}\n",
        *(_stage_plan(stage, data, ai_service) for stage in _CLOUD_STAGES),
        *(
            f'run "reject_{stage}_{sku.lower()}_registry" {{\n  command = plan\n'
            f'  variables {{\n    stage = "{stage}"\n    registry_sku = "{sku}"\n  }}\n'
            "  expect_failures = [var.registry_sku]\n}\n"
            for stage, sku in _REGISTRY_SKU_MISMATCHES
        ),
        (
            'run "reject_image_push_connection_name" {\n  command = plan\n'
            '  variables {\n    stage = "dev"\n'
            '    image_push_principal_id = "azure-image-dev"\n  }\n'
            "  expect_failures = [var.image_push_principal_id]\n}\n"
        ),
    ]
    owned_names = (
        "APP_ENVIRONMENT",
        *(["APP_POSTGRES_HOST"] if data == "postgresql" else []),
        *(["APP_AI_API_BASE", "APP_AI_API_VERSION"] if ai_service == "text" else []),
    )
    for owned in owned_names:
        tests.append(
            f'run "reject_environment_{owned.lower()}" {{\n  command = plan\n'
            '  variables {\n    stage = "dev"\n'
            f'    environment_variables = {{ {owned.lower()} = "override" }}\n'
            "  }\n  expect_failures = [var.environment_variables]\n}\n"
        )
        tests.append(
            f'run "reject_secret_{owned.lower()}" {{\n  command = plan\n'
            '  variables {\n    stage = "dev"\n'
            '    secret_references = [{ name = "override", '
            f'environment_variable = "{owned}", '
            'key_vault_url = "https://example.vault.azure.net/secrets/override" }]\n'
            "  }\n  expect_failures = [var.secret_references]\n}\n"
        )
    starter_iac._check_first_plans(
        root=root / "infra",
        cases="\n".join(tests),
        expected_runs=len(_CLOUD_STAGES)
        + len(_REGISTRY_SKU_MISMATCHES)
        + 2 * len(owned_names),
    )
