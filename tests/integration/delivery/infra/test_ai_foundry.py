"""Offline Microsoft Foundry evidence from installed tools; never a deployment."""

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
    Path(__file__).resolve().parents[4] / "packages/delivery/infra/ai-foundry"
)
TIMEOUT_SECONDS: Final[int] = 300
PRINCIPAL: Final[str] = "00000000-0000-0000-0000-000000000000"
SUBNET: Final[str] = guards.subnet("ai")
ZONES: Final[tuple[str, ...]] = tuple(
    guards.zone(f"privatelink.{zone}")
    for zone in (
        "cognitiveservices.azure.com",
        "openai.azure.com",
        "services.ai.azure.com",
    )
)
OPENAI_USER: Final[str] = "5e0bd9bd-7b93-4f28-af87-19fc36ad61bd"
FOUNDRY_USER: Final[str] = "53ca6127-db72-4b80-b1b0-d745d6d5456d"
# ARM guid() is UUIDv5 over its '-'-joined arguments in this namespace.
ARM_GUID_NAMESPACE: Final[uuid.UUID] = uuid.UUID("11fb06fb-712d-4ddd-98c7-e71bbd588830")
ACCOUNT: Final[str] = (
    "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/example"
    "/providers/Microsoft.CognitiveServices/accounts/sample-foundry-dev"
)
PROJECT: Final[str] = f"{ACCOUNT}/projects/sample-foundry-dev"
MESSAGES: Final[dict[str, str]] = {
    "prod_network": (
        "Staging and production require privateEndpoint: an existing subnet and "
        "the three Foundry private DNS zones."
    ),
    "network": (
        "privateEndpoint needs a subnet ARM ID and the "
        "privatelink.cognitiveservices.azure.com, privatelink.openai.azure.com and "
        "privatelink.services.ai.azure.com private DNS zone ARM IDs."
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
    "all_clients": (
        "allowAllPublicClients needs allowPublicNetworkAccess and no allowedIpRanges."
    ),
    "workspace_empty": "logAnalyticsWorkspaceId must be omitted or non-empty.",
}
# Platform defaults that the sources must never restate; networkAcls is set only
# for the explicit public opt-in.
RESTATED_DEFAULTS: Final[tuple[str, ...]] = (
    "restrictOutboundNetworkAccess",
    "dynamicThrottlingEnabled",
    "versionUpgradeOption",
    "raiPolicyName",
    "apiProperties",
    "encryption",
    "userOwnedStorage",
)
_Network = tuple[str, tuple[str, ...]]
_PRIVATE = (SUBNET, ZONES)
# Shared positive/negative tables drive both the Bicep and Terraform guards.
NETWORK_CASES: Final[tuple[guards.NetworkCase[_Network], ...]] = (
    ("dev", None, None),
    ("test", _PRIVATE, None),
    ("staging", _PRIVATE, None),
    ("prod", _PRIVATE, None),
    ("prod", (SUBNET, ZONES[::-1]), None),
    ("prod", (SUBNET, (ZONES[0].upper(), *ZONES[1:])), "network"),
    ("prod", None, "prod_network"),
    ("staging", None, "prod_network"),
    ("dev", (SUBNET, ()), "network"),
    ("dev", (SUBNET, ZONES[:2]), "network"),
    ("dev", (SUBNET, (*ZONES[:2], ZONES[1])), "network"),
    ("dev", (SUBNET, (*ZONES, ZONES[0])), "network"),
    (
        "dev",
        (
            SUBNET,
            (*ZONES[:2], ZONES[2].replace("services.ai.azure.com", "api.azureml.ms")),
        ),
        "network",
    ),
    ("dev", (SUBNET, (*ZONES[:2], f"{ZONES[2]}/extra")), "network"),
    (
        "dev",
        (SUBNET, (*ZONES[:2], ZONES[2].replace("/privateDnsZones/", "/dnsZones/"))),
        "network",
    ),
    ("dev", (SUBNET.replace("/subnets/", "/subnet/"), ZONES), "network"),
    ("dev", (SUBNET.rsplit("/subnets/", 1)[0], ZONES), "network"),
)
PUBLIC_CASES: Final[tuple[guards.PublicCase[_Network], ...]] = guards.public_cases(
    _PRIVATE
)
# Rows: public opt-in, IP ranges, all-clients opt-in, expected error.
ALL_CLIENTS_CASES: Final[tuple[tuple[bool, list[str], bool, str | None], ...]] = (
    (False, [], False, None),
    (True, ["203.0.113.0/24"], False, None),
    (True, [], True, None),
    (False, [], True, "all_clients"),
    (True, ["203.0.113.0/24"], True, "all_clients"),
)


def _run(name: str, workdir: Path, *arguments: str) -> subprocess.CompletedProcess[str]:
    return iac.run(name, workdir, *arguments, timeout=TIMEOUT_SECONDS)


def _bicep_network(network: _Network | None) -> str:
    if network is None:
        return "null"
    zones = ", ".join(f"'{zone}'" for zone in network[1])
    return f"{{ subnetId: '{network[0]}', privateDnsZoneIds: [{zones}] }}"


def _terraform_network(network: _Network | None) -> dict[str, object] | None:
    if network is None:
        return None
    return {"subnet_id": network[0], "private_dns_zone_ids": list(network[1])}


def _bicep_cases() -> list[iac.Case]:
    return [
        *guards.bicep_cases(NETWORK_CASES, PUBLIC_CASES, render=_bicep_network),
        *(
            (
                (
                    f"requireAllClients({str(allow).lower()}, {ranges!r}, "
                    f"{str(allow_all).lower()})"
                ),
                error,
            )
            for allow, ranges, allow_all, error in ALL_CLIENTS_CASES
        ),
    ]


def _terraform_cases() -> list[iac.VariableCase]:
    return [
        *guards.terraform_cases(
            NETWORK_CASES, PUBLIC_CASES, private=_PRIVATE, render=_terraform_network
        ),
        *(
            (
                {
                    "allow_public_network_access": allow,
                    "allowed_ip_ranges": ranges,
                    "allow_all_public_clients": allow_all,
                },
                error and "allow_all_public_clients",
            )
            for allow, ranges, allow_all, error in ALL_CLIENTS_CASES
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
    return iac.relocate(SOURCE, tmp_path / "consumer/ai-foundry")


def test_sources_are_self_contained_and_never_expose_keys(relocated: Path) -> None:
    bicep, terraform = iac.self_contained_sources(relocated, MESSAGES)
    for forbidden in ("listKeys", "listSecrets"):
        assert forbidden not in bicep
    # No model is hard-coded; examples live only in tests/dev.bicepparam and README.
    assert "gpt-" not in bicep + terraform
    for name in RESTATED_DEFAULTS:
        assert name not in bicep + terraform, f"{name} restates a platform default"
    assert len(iac.shared_resource_types(bicep, terraform)) == 8
    for role in (OPENAI_USER, FOUNDRY_USER):
        assert role in bicep
        assert role in terraform


def test_bicep_format_lint_build_and_examples(relocated: Path) -> None:
    folder = relocated / "bicep"
    template = json.loads(iac.clean_build(folder, _run))
    resources = template["resources"]
    assert len(resources) == 9
    foundry = resources["foundry"]
    assert foundry["kind"] == "AIServices"
    assert foundry["identity"] == {"type": "SystemAssigned"}
    # Public access is disabled unless dev or test opts in to a deny-by-default ACL.
    properties = foundry["properties"]
    for fragment in (
        "'allowProjectManagement', true()",
        "'customSubDomainName', parameters('name')",
        "'disableLocalAuth', true()",
        (
            "'publicNetworkAccess', if(parameters('allowPublicNetworkAccess'), "
            "'Enabled', 'Disabled')"
        ),
        (
            "if(parameters('allowPublicNetworkAccess'), createObject('networkAcls', "
            "createObject('defaultAction', variables('aclDefault'), 'ipRules'"
        ),
    ):
        assert fragment in properties, fragment
    assert resources["project"]["properties"] == {}
    deployments = resources["modelDeployments"]
    assert deployments["copy"]["mode"] == "serial"
    assert deployments["copy"]["batchSize"] == 1
    assert "project" in deployments["dependsOn"]
    assert deployments["properties"]["model"]["format"] == (
        "[coalesce(tryGet(parameters('deployments')[copyIndex()], 'format'), 'OpenAI')]"
    )
    for assignment, variable, role in (
        ("inferenceAccess", "openAiUser", OPENAI_USER),
        ("projectAccess", "foundryUser", FOUNDRY_USER),
    ):
        assert template["variables"][variable] == role
        assert resources[assignment]["properties"] == {
            "roleDefinitionId": (
                "[subscriptionResourceId('Microsoft.Authorization/roleDefinitions', "
                f"variables('{variable}'))]"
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
    # The endpoint binds only after the account, project and deployments settle.
    assert resources["endpoint"]["dependsOn"] == [
        "foundry",
        "modelDeployments",
        "project",
    ]
    assert set(template["outputs"]) == {
        "foundryResourceId",
        "projectResourceId",
        "openAiEndpoint",
        "projectEndpoint",
    }
    parameters = template["parameters"]
    for required in ("location", "name", "stage", "principalId"):
        assert "defaultValue" not in parameters[required]
    assert parameters["principalId"]["minLength"] == len(PRINCIPAL)
    assert parameters["principalId"]["maxLength"] == len(PRINCIPAL)
    assert parameters["deployments"]["defaultValue"] == []
    assert parameters["allowAllPublicClients"]["defaultValue"] is False
    guards.assert_guarded_parameters(parameters)
    # Guards stay in the template, so a direct deployment fails ARM validation too.
    assert iac.guarded(template["variables"]) == {
        "network",
        "ipRanges",
        "aclDefault",
        "workspaceId",
    }
    iac.build_examples(folder, _run)


@pytest.mark.parametrize(
    ("pattern", "replacement", "error"),
    [
        guards.PROD_NETWORK_EXAMPLE,
        (r"\s*'[^']*privatelink\.openai\.azure\.com'", "", "network"),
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
        ("'sample-foundry-dev'", "'a'", "BCP333"),
        ("'sample-foundry-dev'", f"'{'a' * 65}'", "BCP332"),
        ("'dev'", "'production'", "BCP033"),
        ("    capacity: 10\n", "", "BCP035"),
        ("    capacity: 10\n", "    capacity: 10\n    raiPolicyName: 'x'\n", "BCP037"),
    ],
)
def test_bicep_native_constraints_reject_development_example(
    relocated: Path, pattern: str, replacement: str, diagnostic: str
) -> None:
    example = relocated / "bicep/tests/dev.bicepparam"
    stderr = iac.rejected_example(example, _run, re.escape(pattern), replacement)
    assert f"Error {diagnostic}" in stderr, stderr


def test_bicep_guards_accept_and_reject_shared_cases(relocated: Path) -> None:
    imports = (
        "requirePrivateEndpoint",
        "requirePublicAccess",
        "requireAllClients",
        "requireWorkspace",
    )
    grants = {
        "inferenceName": (ACCOUNT, OPENAI_USER, "inference_access"),
        "projectName": (PROJECT, FOUNDRY_USER, "project_access"),
    }
    values = iac.assert_bicep_guards(
        relocated / "bicep",
        _run,
        imports,
        _bicep_cases(),
        MESSAGES,
        # Terraform's uuidv5() names (asserted in its mocked plan) equal Bicep guid().
        extra={
            param: f"guid('{scope}', '{PRINCIPAL}', '{role}')"
            for param, (scope, role, _) in grants.items()
        },
    )
    tftest = (SOURCE / "terraform/tests/ai-foundry.tftest.hcl").read_text(
        encoding="utf-8"
    )
    for param, (scope, role, resource) in grants.items():
        expected = uuid.uuid5(ARM_GUID_NAMESPACE, f"{scope}-{PRINCIPAL}-{role}")
        assert values[param] == str(expected)
        assert f'azapi_resource.{resource}.name == "{expected}"' in tftest


def test_terraform_sources_are_canonically_formatted(relocated: Path) -> None:
    iac.ok(_run("terraform", relocated / "terraform", "fmt", "-check", "-recursive"))


def test_terraform_variable_contract_without_provider(tmp_path: Path) -> None:
    baseline = {
        "resource_group_id": guards.NETWORK_GROUP,
        "location": "swedencentral",
        "name": "sample-foundry-dev",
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
    assert "Success! 8 passed, 0 failed." in output, output
