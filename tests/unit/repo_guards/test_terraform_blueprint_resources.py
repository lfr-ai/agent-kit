"""The Azure Terraform skill, blueprint, and plan reviewer stay valid."""

import json
from pathlib import Path
import re
import runpy
import sys

import pytest
from scripts.checks.resources import _reachable
import yaml

_ROOT = Path(__file__).resolve().parents[3]
_TERRAFORM = _ROOT / "packages/terraform/.apm/skills/kit-terraform-validation"
_REFERENCES = _TERRAFORM / "references"
_BLUEPRINT = _TERRAFORM / "assets/blueprint"
_REVIEWER = _TERRAFORM / "assets/review_plan.py"
_INSTRUCTION = _TERRAFORM.parents[1] / "instructions/kit-terraform.instructions.md"
_WORKFLOW = _BLUEPRINT / "github/terraform-plan.yml.template"
_STORAGE = _BLUEPRINT / "modules/storage"
_MAX_DESCRIPTION = 110
_MAX_BODY_LINES = 300
_FRONTMATTER = re.compile(r"\A---\n(?P<meta>.*?)\n---\n(?P<body>.*)\Z", re.DOTALL)
_HCL_SUFFIXES = (".tf.template", ".tfvars.template", ".hcl.template")
_HCL_TEMPLATES = sorted(
    path for path in _BLUEPRINT.rglob("*.template") if path.name.endswith(_HCL_SUFFIXES)
)
_TF_TEMPLATES = sorted(_BLUEPRINT.rglob("*.tf.template"))
_AZURE_PROVIDERS = frozenset({"azurerm", "azapi"})
_AZURE_SOURCES = frozenset({"hashicorp/azurerm", "azure/azapi"})
_AZURE_TYPE_PREFIXES = ("azurerm_", "azapi_")
_CLOSERS = {"}": ("{", "${"), "]": ("[",), ")": ("(",)}
_AZURERM = "registry.terraform.io/hashicorp/azurerm"
_AZAPI = "registry.terraform.io/azure/azapi"


def _frontmatter(path: Path) -> tuple[dict[str, str], str]:
    match = _FRONTMATTER.match(path.read_text(encoding="utf-8"))
    assert match, f"{path.name} has no frontmatter"
    meta = yaml.safe_load(match["meta"])
    assert isinstance(meta, dict)
    return {str(key): str(value) for key, value in meta.items()}, match["body"]


def _skip_comment(text: str, index: int) -> int:
    """Return the index after a comment starting at ``index``, or ``index``."""
    if text.startswith("/*", index):
        end = text.find("*/", index + 2)
        return len(text) if end < 0 else end + 2
    if text[index] == "#" or text.startswith("//", index):
        end = text.find("\n", index)
        return len(text) if end < 0 else end
    return index


def _string_step(text: str, index: int, stack: list[str]) -> int:
    """Advance inside a quoted string; return -1 when the string is broken."""
    if text[index] == "\\":
        return index + 2
    if text.startswith(("${", "%{"), index):
        stack.append("${")
        return index + 2
    if text[index] == "\n":
        return -1
    if text[index] == '"':
        stack.pop()
    return index + 1


def _code_step(text: str, index: int, stack: list[str]) -> int:
    """Advance over code; return -1 on an unmatched closing bracket."""
    skipped = _skip_comment(text, index)
    if skipped != index:
        return skipped
    char = text[index]
    if char in '"{[(':
        stack.append(char)
    elif char in _CLOSERS:
        if not stack or stack[-1] not in _CLOSERS[char]:
            return -1
        stack.pop()
    return index + 1


def _hcl_balanced(text: str) -> bool:
    """Check bracket and quote balance, honoring comments and interpolation."""
    stack: list[str] = []
    index = 0
    while 0 <= index < len(text):
        step = _string_step if stack and stack[-1] == '"' else _code_step
        index = step(text, index, stack)
    return index >= 0 and not stack


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _labels(pattern: str, paths: list[Path]) -> set[str]:
    """Return every first block label matched by ``pattern`` across ``paths``."""
    return {label for path in paths for label in re.findall(pattern, _read(path))}


def _plan(changes: list[tuple[str, str, list[str]]]) -> dict[str, object]:
    return {
        "format_version": "1.2",
        "terraform_version": "1.17.0",
        "resource_changes": [
            {
                "address": address,
                "type": address.split(".")[0],
                "name": address.split(".")[1],
                "provider_name": provider,
                "change": {"actions": actions},
            }
            for address, provider, actions in changes
        ],
    }


def _reviewer() -> dict[str, object]:
    return runpy.run_path(str(_REVIEWER))


def _run_reviewer(
    plan: dict[str, object], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> int:
    path = tmp_path / "plan.json"
    path.write_text(json.dumps(plan), encoding="utf-8")
    monkeypatch.setattr(sys, "argv", ["review_plan.py", "--file", str(path)])
    main = _reviewer()["main"]
    assert callable(main)
    result = main()
    assert isinstance(result, int)
    return result


def test_terraform_skill_description_targets_azure() -> None:
    meta, body = _frontmatter(_TERRAFORM / "SKILL.md")

    assert set(meta) == {"name", "description", "license"}
    assert meta["name"] == _TERRAFORM.name
    assert meta["license"] == "MIT"
    assert meta["description"] == (
        "Use when writing Terraform for Azure, or reviewing a plan for "
        "destructive or ownership changes."
    )
    assert len(meta["description"]) <= _MAX_DESCRIPTION
    assert len(body.splitlines()) <= _MAX_BODY_LINES


def test_every_resource_is_reachable() -> None:
    reached = _reachable(_TERRAFORM / "SKILL.md")
    resources = [
        path.resolve()
        for folder in ("references", "assets")
        for path in (_TERRAFORM / folder).rglob("*")
        if path.is_file() and "__pycache__" not in path.parts
    ]

    assert resources
    assert [path for path in resources if path not in reached] == []


@pytest.mark.parametrize(
    "reference", sorted(_REFERENCES.glob("*.md")), ids=lambda path: path.name
)
def test_references_cite_official_sources(reference: Path) -> None:
    sources = _read(reference).partition("\n## Sources\n")[2]

    assert sources, f"{reference.name} has no Sources section"
    links = re.findall(r"<(https?://[^>]+)>|\]\((https?://[^)\s]+)\)", sources)
    assert links
    assert all(link.startswith("https://") for pair in links for link in pair if link)


def test_azure_provider_reference_records_when_facts_were_checked() -> None:
    text = _read(_REFERENCES / "azure-providers.md")

    assert "checked in 2026-11" in text
    for term in ("hashicorp/azurerm", "Azure/azapi", "Azure/avm-res-", "ARM_USE_OIDC"):
        assert term in text


@pytest.mark.parametrize(
    "template",
    _HCL_TEMPLATES,
    ids=lambda path: path.relative_to(_BLUEPRINT).as_posix(),
)
def test_blueprint_hcl_is_balanced(template: Path) -> None:
    text = _read(template)

    assert text.strip()
    assert text.endswith("\n")
    assert "\r" not in text
    assert _hcl_balanced(text), template.name


@pytest.mark.parametrize(
    ("text", "balanced"),
    [
        ('a = "${var.x}-${var.y}"\nb = { c = [1, (2)] }\n', True),
        ('# comment with { and "\nblock {\n  a = "x}"\n}\n', True),
        ("/* { */ x = [1]\n", True),
        ("block {\n  a = [1, 2\n}\n", False),
        ('a = "unterminated\n', False),
        ("a = 1 }\n", False),
    ],
)
def test_balance_checker_detects_errors(text: str, balanced: bool) -> None:
    assert _hcl_balanced(text) is balanced


def test_blueprint_targets_only_azure() -> None:
    sources = _labels(r'(?m)^\s*source\s*=\s*"([^".][^"]*)"', _TF_TEMPLATES)
    resource_types = _labels(r'(?m)^(?:resource|data)\s+"(\w+)"', _HCL_TEMPLATES)
    providers = _labels(r'(?m)^(?:provider|mock_provider)\s+"(\w+)"', _HCL_TEMPLATES)

    assert _labels(r'backend\s+"(\w+)"', _TF_TEMPLATES) == {"azurerm"}
    assert sources
    assert {source.casefold() for source in sources} <= _AZURE_SOURCES
    assert resource_types
    assert all(name.startswith(_AZURE_TYPE_PREFIXES) for name in resource_types)
    assert providers
    assert providers <= _AZURE_PROVIDERS
    # The bundled terraform ruleset runs its recommended preset without a block.
    assert _labels(r'(?m)^plugin\s+"(\w+)"', [_BLUEPRINT / ".tflint.hcl.template"]) == {
        "azurerm",
    }
    assert [path.name for path in (_BLUEPRINT / "github").iterdir()] == [
        "terraform-plan.yml.template"
    ]


def test_child_module_minimum_matches_root_provider_constraint() -> None:
    root = re.search(
        r'version = "~> (\d+)\.(\d+)"', _read(_BLUEPRINT / "versions.tf.template")
    )
    child = re.search(
        r'(?m)^\s+version\s+= ">= (\d+)\.(\d+)\.0, < (\d+)\.0\.0"',
        _read(_STORAGE / "versions.tf.template"),
    )

    assert root
    assert child
    major, minor = int(root[1]), int(root[2])
    assert (int(child[1]), int(child[2]), int(child[3])) == (major, minor, major + 1)
    assert re.search(
        r'plugin "azurerm" \{[^}]*version = "\d+\.\d+\.\d+"',
        _read(_BLUEPRINT / ".tflint.hcl.template"),
    )


def test_azure_blueprint_keeps_secure_defaults() -> None:
    storage = _read(_STORAGE / "main.tf.template")

    assert 'backend "azurerm" {}' in _read(_BLUEPRINT / "versions.tf.template")
    for environment in ("dev", "prod"):
        backend = _read(_BLUEPRINT / f"environments/{environment}/backend.hcl.template")
        assert re.search(r"(?m)^use_azuread_auth\s*=\s*true$", backend)
        assert not re.search(r"(?m)^(?:access_key|sas_token)\b", backend)
    providers = _read(_BLUEPRINT / "providers.tf.template")
    assert "storage_use_azuread = true" in providers
    # AzureRM 5.x defaults (refuse non-empty group deletion, register no
    # providers, HTTPS only, TLS 1.2, no public nested items) are not restated.
    for restated in (
        "prevent_deletion_if_contains_resources",
        "resource_provider_registrations",
    ):
        assert restated not in providers
    for restated in (
        "account_kind",
        "https_traffic_only_enabled",
        "min_tls_version",
        "allow_nested_items_to_be_public",
    ):
        assert not re.search(rf"(?m)^\s*{restated}\s*=", storage)
    tests = _read(_STORAGE / "tests/storage.tftest.hcl.template")
    # The mock provider does not apply provider defaults, so the module tests
    # coalesce each unset attribute to its AzureRM default.
    for effective in (
        'coalesce(azurerm_storage_account.this.min_tls_version, "TLS1_2") == "TLS1_2"',
        "coalesce(azurerm_storage_account.this.https_traffic_only_enabled, true)\n",
        (
            "coalesce(azurerm_storage_account.this.allow_nested_items_to_be_public,"
            " false) == false"
        ),
    ):
        assert effective in tests
    for setting in (
        "shared_access_key_enabled",
        "infrastructure_encryption_enabled",
        "versioning_enabled",
    ):
        assert re.search(rf"(?m)^\s*{setting}\s*=\s*(?:true|false)$", storage)
    assert re.search(r"(?m)^\s*shared_access_key_enabled\s*=\s*false$", storage)
    assert re.search(r"(?m)^\s*infrastructure_encryption_enabled\s*=\s*true$", storage)
    assert re.search(
        r'public_network_access\s*=\s*var\.public_network_access_enabled \? "Enabled" : "Disabled"',
        storage,
    )
    assert re.search(
        r'variable "public_network_access_enabled" \{[^}]*default\s*=\s*false',
        _read(_STORAGE / "variables.tf.template"),
    )
    assert "prevent_destroy = true" in _read(_BLUEPRINT / "main.tf.template")
    assert "*.tfstate" in _read(_BLUEPRINT / "gitignore.template")


def test_plan_workflow_uses_azure_oidc_with_least_privilege() -> None:
    workflow = yaml.safe_load(_read(_WORKFLOW))

    assert isinstance(workflow, dict)
    assert workflow["permissions"] == {"contents": "read"}
    jobs = workflow["jobs"]
    assert "permissions" not in jobs["static"]
    plan = jobs["plan"]
    assert plan["permissions"] == {"contents": "read", "id-token": "write"}
    assert plan["env"]["ARM_USE_OIDC"] == "true"
    for arm, variable in (
        ("CLIENT_ID", "DEPLOY_CLIENT_ID"),
        ("TENANT_ID", "TENANT_ID"),
        ("SUBSCRIPTION_ID", "SUBSCRIPTION_ID"),
    ):
        assert plan["env"][f"ARM_{arm}"] == f"${{{{ vars.AZURE_{variable} }}}}"
    steps = [step for job in jobs.values() for step in job["steps"]]
    uses = [step["uses"] for step in steps if "uses" in step]
    assert uses
    assert all(action.endswith("@PIN_FULL_COMMIT_SHA") for action in uses)
    setups = [step for step in steps if "setup-terraform" in step.get("uses", "")]
    assert len(setups) == len(jobs)
    assert all(step["with"]["terraform_wrapper"] is False for step in setups)


def test_terraform_instruction_targets_azure_files_within_budget() -> None:
    meta, body = _frontmatter(_INSTRUCTION)

    assert set(meta) == {"description", "applyTo"}
    assert meta["applyTo"] == "**/*.tf,**/*.tfvars,**/*.tfvars.json"
    assert "use_azuread_auth = true" in body
    assert "`kit-terraform-validation`" in body.strip().splitlines()[-1]


def test_reviewer_classifies_azurerm_and_azapi_resources() -> None:
    analyze = _reviewer()["analyze_plan"]
    assert callable(analyze)
    plan = _plan(
        [
            ("azurerm_storage_account.this", _AZURERM, ["delete", "create"]),
            ("azurerm_role_assignment.reader", _AZURERM, ["update"]),
            ("azurerm_resource_group.this", _AZURERM, ["no-op"]),
            ("azurerm_key_vault.main", _AZURERM, ["delete"]),
            ("azapi_resource.preview", _AZAPI, ["create"]),
            ("azurerm_client_config.current", _AZURERM, ["read"]),
        ]
    )

    groups = analyze(plan)

    assert isinstance(groups, dict)
    assert groups["replace"] == ["azurerm_storage_account.this"]
    assert groups["update"] == ["azurerm_role_assignment.reader"]
    assert groups["no-op"] == ["azurerm_resource_group.this"]
    assert groups["delete"] == ["azurerm_key_vault.main"]
    assert groups["create"] == ["azapi_resource.preview"]
    assert groups["read"] == ["azurerm_client_config.current"]


def test_reviewer_flags_storage_account_replacement(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    plan = _plan(
        [
            ("azurerm_storage_account.this", _AZURERM, ["create", "delete"]),
            ("azurerm_storage_container.state", _AZURERM, ["update"]),
        ]
    )

    assert _run_reviewer(plan, tmp_path, monkeypatch) == 4
    output = capsys.readouterr()
    assert json.loads(output.out)["summary"]["replace"] == 1
    assert "no apply is authorized" in output.err


def test_reviewer_flags_key_vault_deletion(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    plan = _plan(
        [
            ("azurerm_key_vault.main", _AZURERM, ["delete"]),
            ("azapi_resource.preview", _AZAPI, ["delete", "create"]),
        ]
    )

    assert _run_reviewer(plan, tmp_path, monkeypatch) == 3
    output = capsys.readouterr()
    summary = json.loads(output.out)["summary"]
    assert summary["delete"] == 1
    assert summary["replace"] == 1
    assert "no apply is authorized" in output.err


def test_reviewer_passes_non_destructive_azure_plan(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    plan = _plan(
        [
            ("azurerm_storage_account.this", _AZURERM, ["create"]),
            ("azapi_update_resource.tls", _AZAPI, ["update"]),
            ("azurerm_resource_group.this", _AZURERM, ["no-op"]),
        ]
    )

    assert _run_reviewer(plan, tmp_path, monkeypatch) == 0
    assert json.loads(capsys.readouterr().out)["summary"]["create"] == 1


def test_reviewer_rejects_incomplete_azure_plan(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    plan = _plan([("azurerm_storage_account.this", _AZURERM, ["create"])])
    plan["complete"] = False

    assert _run_reviewer(plan, tmp_path, monkeypatch) == 2
    assert "Cannot review plan" in capsys.readouterr().err
