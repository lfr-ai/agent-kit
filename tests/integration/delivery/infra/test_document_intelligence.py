"""Offline Document Intelligence evidence from installed tools; never a deployment."""

from __future__ import annotations

import json
from pathlib import Path
import re
from typing import TYPE_CHECKING, Final
import uuid

import pytest
from tests.integration.delivery.infra import guards, iac

if TYPE_CHECKING:
    import subprocess

SOURCE: Final[Path] = (
    Path(__file__).resolve().parents[4]
    / "packages/delivery/infra/document-intelligence"
)
TIMEOUT_SECONDS: Final[int] = 300
PRINCIPAL: Final[str] = "00000000-0000-0000-0000-000000000000"
SUBNET: Final[str] = guards.subnet("docs")
ZONE: Final[str] = guards.zone("privatelink.cognitiveservices.azure.com")
COGNITIVE_SERVICES_USER: Final[str] = "a97b65f3-24c7-4388-baec-2e87135dc908"
# ARM guid() is UUIDv5 over its '-'-joined arguments in this namespace.
ARM_GUID_NAMESPACE: Final[uuid.UUID] = uuid.UUID("11fb06fb-712d-4ddd-98c7-e71bbd588830")
ACCOUNT: Final[str] = (
    "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/example"
    "/providers/Microsoft.CognitiveServices/accounts/sample-docs-dev"
)
MESSAGES: Final[dict[str, str]] = {
    "prod_network": (
        "Staging and production require privateEndpoint: an existing subnet and "
        "privatelink.cognitiveservices.azure.com zone."
    ),
    "network": (
        "privateEndpoint needs a subnet ARM ID and a "
        "privatelink.cognitiveservices.azure.com private DNS zone ARM ID."
    ),
    "prod_workspace": (
        "Staging and production require logAnalyticsWorkspaceId: an existing "
        "Log Analytics workspace for diagnostics."
    ),
    "public_stage": (
        "allowPublicNetworkAccess is only for dev or test without privateEndpoint."
    ),
    "ranges_need_public": "allowedIpRanges needs allowPublicNetworkAccess.",
    "ip_range": (
        "allowedIpRanges must hold IPv4 addresses or CIDR ranges, "
        "such as 203.0.113.0/24."
    ),
    "workspace_empty": "logAnalyticsWorkspaceId must be omitted or non-empty.",
}
# Platform defaults that the sources must never restate; networkAcls is set only
# for the explicit public opt-in.
RESTATED_DEFAULTS: Final[tuple[str, ...]] = (
    "restrictOutboundNetworkAccess",
    "dynamicThrottlingEnabled",
    "apiProperties",
    "encryption",
    "userOwnedStorage",
)
_PRIVATE = (SUBNET, ZONE)
# Shared positive/negative tables drive both the Bicep and Terraform guards.
NETWORK_CASES: Final[guards.NetworkCases] = (
    *guards.network_cases(
        _PRIVATE,
        ZONE.replace("cognitiveservices", "openai"),
        ZONE.replace("/privatelink.", "/example."),
    ),
    ("prod", (SUBNET, ZONE.upper()), "network"),
)
PUBLIC_CASES: Final[guards.PublicCases] = guards.public_cases(_PRIVATE)


def _run(name: str, workdir: Path, *arguments: str) -> subprocess.CompletedProcess[str]:
    return iac.run(name, workdir, *arguments, timeout=TIMEOUT_SECONDS)


def _terraform_cases() -> list[iac.VariableCase]:
    return [
        *guards.terraform_cases(
            NETWORK_CASES,
            PUBLIC_CASES,
            private=_PRIVATE,
            render=iac.terraform_network,
        ),
        ({"name": "a1"}, None),
        ({"name": "a"}, "name"),
        ({"name": "a" * 65}, "name"),
        ({"stage": "production"}, "stage"),
        ({"location": " "}, "location"),
        ({"principal_id": "app"}, "principal_id"),
        ({"principal_id": "z" * 36}, "principal_id"),
        ({"resource_group_id": "example"}, "resource_group_id"),
    ]


@pytest.fixture
def relocated(tmp_path: Path) -> Path:
    """Copy only this composition elsewhere and prove the copy is byte-identical."""
    return iac.relocate(SOURCE, tmp_path / "consumer/document-intelligence")


def test_sources_are_self_contained_and_never_expose_keys(relocated: Path) -> None:
    bicep, terraform = iac.self_contained_sources(relocated, MESSAGES)
    for forbidden in ("listKeys", "listSecrets"):
        assert forbidden not in bicep
    for name in RESTATED_DEFAULTS:
        assert name not in bicep + terraform, f"{name} restates a platform default"
    assert len(iac.shared_resource_types(bicep, terraform)) == 6
    assert COGNITIVE_SERVICES_USER in bicep
    assert COGNITIVE_SERVICES_USER in terraform


def test_bicep_format_lint_build_and_examples(relocated: Path) -> None:
    folder = relocated / "bicep"
    iac.assert_bicep_clean(folder, _run)
    template = json.loads(iac.build_bicep(folder, _run))
    resources = template["resources"]
    assert len(resources) == 6
    account = resources["account"]
    assert account["kind"] == "FormRecognizer"
    assert account["sku"] == {"name": "S0"}
    assert set(account) & {"identity", "zones"} == set()
    # Public access is disabled unless dev or test opts in to a deny-by-default ACL.
    properties = account["properties"]
    for fragment in (
        "'customSubDomainName', parameters('name')",
        "'disableLocalAuth', true()",
        (
            "'publicNetworkAccess', if(parameters('allowPublicNetworkAccess'), "
            "'Enabled', 'Disabled')"
        ),
        (
            "if(parameters('allowPublicNetworkAccess'), createObject('networkAcls', "
            "createObject('defaultAction', 'Deny', 'ipRules'"
        ),
    ):
        assert fragment in properties, fragment
    assert template["variables"]["cognitiveServicesUser"] == COGNITIVE_SERVICES_USER
    assert resources["analyzeAccess"]["properties"] == {
        "roleDefinitionId": (
            "[subscriptionResourceId('Microsoft.Authorization/roleDefinitions', "
            "variables('cognitiveServicesUser'))]"
        ),
        "principalId": "[parameters('principalId')]",
        "principalType": "ServicePrincipal",
    }
    guards.assert_account_network_and_protection(
        resources,
        {
            "logs": [{"categoryGroup": "allLogs", "enabled": True}],
            "metrics": [{"category": "AllMetrics", "enabled": True}],
        },
    )
    assert set(template["outputs"]) == {"documentIntelligenceResourceId", "endpoint"}
    parameters = template["parameters"]
    for required in ("location", "name", "stage", "principalId"):
        assert "defaultValue" not in parameters[required]
    assert parameters["principalId"]["minLength"] == len(PRINCIPAL)
    assert parameters["principalId"]["maxLength"] == len(PRINCIPAL)
    guards.assert_guarded_parameters(parameters)
    # Guards stay in the template, so a direct deployment fails ARM validation too.
    assert iac.guarded(template["variables"]) == {"network", "ipRanges", "workspaceId"}
    iac.build_examples(folder, _run)


@pytest.mark.parametrize(
    ("pattern", "replacement", "error"),
    [
        guards.PROD_NETWORK_EXAMPLE,
        (
            "privatelink.cognitiveservices.azure.com'",
            "privatelink.openai.azure.com'",
            "network",
        ),
        guards.PROD_WORKSPACE_EXAMPLE,
    ],
)
def test_bicep_production_example_rejects_unsafe_values(
    relocated: Path, pattern: str, replacement: str, error: str
) -> None:
    example = relocated / "bicep/tests/prod.bicepparam"
    stderr = iac.rejected_example(example, _run, pattern, replacement, flags=re.DOTALL)
    assert MESSAGES[error] in stderr, stderr


@pytest.mark.parametrize(
    ("pattern", "replacement", "diagnostic"),
    [
        ("'sample-docs-dev'", "'a'", "BCP333"),
        ("'sample-docs-dev'", f"'{'a' * 65}'", "BCP332"),
        ("'dev'", "'production'", "BCP033"),
    ],
)
def test_bicep_native_constraints_reject_development_example(
    relocated: Path, pattern: str, replacement: str, diagnostic: str
) -> None:
    example = relocated / "bicep/tests/dev.bicepparam"
    stderr = iac.rejected_example(example, _run, re.escape(pattern), replacement)
    assert f"Error {diagnostic}" in stderr, stderr


def test_bicep_guards_accept_and_reject_shared_cases(relocated: Path) -> None:
    imports = ("requirePrivateEndpoint", "requirePublicAccess", "requireWorkspace")
    expected_name = uuid.uuid5(
        ARM_GUID_NAMESPACE, f"{ACCOUNT}-{PRINCIPAL}-{COGNITIVE_SERVICES_USER}"
    )
    values = iac.assert_bicep_guards(
        relocated / "bicep",
        _run,
        imports,
        guards.bicep_cases(NETWORK_CASES, PUBLIC_CASES, render=iac.bicep_network),
        MESSAGES,
        # Terraform's uuidv5() name (asserted in its mocked plan) equals Bicep guid().
        extra={
            "roleName": (
                f"guid('{ACCOUNT}', '{PRINCIPAL}', '{COGNITIVE_SERVICES_USER}')"
            )
        },
    )
    assert values["roleName"] == str(expected_name)
    tftest = (SOURCE / "terraform/tests/document-intelligence.tftest.hcl").read_text(
        encoding="utf-8"
    )
    assert f'"{expected_name}"' in tftest


def test_terraform_sources_are_canonically_formatted(relocated: Path) -> None:
    iac.ok(_run("terraform", relocated / "terraform", "fmt", "-check", "-recursive"))


def test_terraform_variable_contract_without_provider(tmp_path: Path) -> None:
    baseline = {
        "resource_group_id": guards.NETWORK_GROUP,
        "location": "westeurope",
        "name": "sample-docs-dev",
        "stage": "dev",
        "principal_id": PRINCIPAL,
    }
    variables = SOURCE / "terraform/variables.tf"
    cases = _terraform_cases()
    iac.assert_variable_contract(tmp_path, variables, _run, baseline, cases)


def test_terraform_full_validation_and_mock_plans(relocated: Path) -> None:
    folder = relocated / "terraform"
    iac.init_from_mirror(folder, _run)
    output = iac.mock_plans(folder, _run)
    assert "Success! 7 passed, 0 failed." in output, output
