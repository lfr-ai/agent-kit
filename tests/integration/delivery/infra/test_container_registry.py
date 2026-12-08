"""Offline Azure Container Registry evidence from installed tools; never a deployment."""

from __future__ import annotations

import json
from pathlib import Path
import re
from typing import TYPE_CHECKING, Final

import pytest
from tests.integration.delivery.infra import guards, iac

if TYPE_CHECKING:
    from collections.abc import Mapping
    import subprocess

SOURCE: Final[Path] = (
    Path(__file__).resolve().parents[4] / "packages/delivery/infra/container-registry"
)
# The pinned AzAPI provider starts slowly; one mocked test run can take minutes.
TIMEOUT_SECONDS: Final[int] = 900
NAME_LENGTH: Final[tuple[int, int]] = (5, 50)
PRINCIPAL_LENGTH: Final[int] = 36
PRINCIPAL: Final[str] = "00000000-0000-0000-0000-000000000000"
PUSHER: Final[str] = "11111111-1111-1111-1111-111111111111"
ACR_PULL_ROLE: Final[str] = "7f951dda-4ed3-4680-a7ca-43fe172d538d"
ACR_PUSH_ROLE: Final[str] = "8311e382-0749-4cb8-b61a-304f252e45ec"
SUBNET: Final[str] = guards.subnet("registry")
ZONE: Final[str] = guards.zone("privatelink.azurecr.io")
MESSAGES: Final[dict[str, str]] = {
    "sku": "Staging, production and privateEndpoint require sku Premium.",
    "sku_public": (
        "Basic and Standard need allowPublicNetworkAccess without allowedIpRanges; "
        "private access and IP rules require sku Premium."
    ),
    "prod_network": (
        "Staging and production require privateEndpoint: an existing subnet and "
        "privatelink.azurecr.io zone."
    ),
    "network": (
        "privateEndpoint needs a subnet ARM ID and a privatelink.azurecr.io "
        "private DNS zone ARM ID."
    ),
    "prod_workspace": (
        "Staging and production require logAnalyticsWorkspaceId: an existing "
        "Log Analytics workspace for audit logs."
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
# Platform defaults for registries@2025-11-01 that must never be restated. The
# admin user and anonymous pull are the exception: both are disabled explicitly.
RESTATED_DEFAULTS: Final[tuple[str, ...]] = (
    "zoneRedundancy",
    "networkRuleBypassOptions",
    "roleAssignmentMode",
    "dataEndpointEnabled",
)
_PRIVATE = (SUBNET, ZONE)
_RANGES = ["203.0.113.0/24"]
# stage, sku, has private endpoint, allow public access, has IP ranges, error
_SkuCase = tuple[str, str, bool, bool, bool, str | None]
# Shared positive/negative tables drive both the Bicep and Terraform guards.
SKU_CASES: Final[tuple[_SkuCase, ...]] = (
    ("dev", "Basic", False, True, False, None),
    ("test", "Standard", False, True, False, None),
    ("dev", "Premium", False, False, False, None),
    ("dev", "Premium", False, True, True, None),
    ("test", "Premium", True, False, False, None),
    ("staging", "Premium", True, False, False, None),
    ("prod", "Premium", True, False, False, None),
    ("prod", "Standard", True, False, False, "sku"),
    ("staging", "Standard", True, False, False, "sku"),
    ("prod", "Basic", True, False, False, "sku"),
    ("dev", "Basic", True, False, False, "sku"),
    ("test", "Standard", True, False, False, "sku"),
    ("dev", "Basic", False, False, False, "sku_public"),
    ("test", "Standard", False, True, True, "sku_public"),
)
NETWORK_CASES: Final[guards.NetworkCases] = guards.network_cases(
    _PRIVATE,
    ZONE.replace("azurecr", "AzureCR"),
    ZONE.replace("azurecr.io", "vaultcore.azure.net"),
    empty_zone_stage="test",
)
PUBLIC_CASES: Final[guards.PublicCases] = guards.public_cases(_PRIVATE)
# Bicep uses native decorators and types; Terraform uses validation blocks.
NATIVE_TERRAFORM_CASES: Final[tuple[tuple[dict[str, object], str | None], ...]] = (
    ({"name": "a" * NAME_LENGTH[0]}, None),
    ({"name": "a" * NAME_LENGTH[1]}, None),
    ({"name": "a" * (NAME_LENGTH[0] - 1)}, "name"),
    ({"name": "a" * (NAME_LENGTH[1] + 1)}, "name"),
    ({"pull_principal_id": "not-a-guid"}, "pull_principal_id"),
    ({"pull_principal_id": "z" * 36}, "pull_principal_id"),
    ({"push_principal_id": PUSHER}, None),
    ({"push_principal_id": None}, None),
    ({"push_principal_id": "not-a-guid"}, "push_principal_id"),
    ({"push_principal_id": "z" * 36}, "push_principal_id"),
    ({"sku": "Classic"}, "sku"),
    ({"stage": "production"}, "stage"),
    ({"location": " "}, "location"),
    ({"resource_group_id": "example"}, "resource_group_id"),
)


def _run(name: str, workdir: Path, *arguments: str) -> subprocess.CompletedProcess[str]:
    return iac.run(name, workdir, *arguments, timeout=TIMEOUT_SECONDS)


def _bicep_sku(case: _SkuCase) -> str:
    stage, sku, private, allow, ranges, _ = case
    flags = ", ".join(str(flag).lower() for flag in (private, allow, ranges))
    return f"requireSku('{stage}', '{sku}', {flags})"


def _bicep_cases() -> list[iac.Case]:
    return [
        *((_bicep_sku(case), case[-1]) for case in SKU_CASES),
        *guards.bicep_cases(NETWORK_CASES, PUBLIC_CASES, render=iac.bicep_network),
    ]


def _terraform_cases() -> list[iac.VariableCase]:
    # Other inputs are added so only one guard fails; Premium allows private access.
    private = {"private_endpoint": iac.terraform_network(_PRIVATE)}
    diagnostics = {"log_analytics_workspace_id": guards.WORKSPACE}
    return [
        *(
            (
                {
                    "stage": stage,
                    "sku": sku,
                    "allow_public_network_access": allow,
                    "allowed_ip_ranges": _RANGES if ranges else [],
                }
                | (private if has_private else {})
                | (diagnostics if stage in guards.GUARDED_STAGES else {}),
                error and "sku",
            )
            for stage, sku, has_private, allow, ranges, error in SKU_CASES
        ),
        *guards.terraform_cases(
            NETWORK_CASES,
            PUBLIC_CASES,
            private=_PRIVATE,
            render=iac.terraform_network,
            common={"sku": "Premium"},
        ),
        # The baseline is Basic, which needs the explicit public opt-in.
        *(
            ({"allow_public_network_access": True} | values, error)
            for values, error in NATIVE_TERRAFORM_CASES
        ),
    ]


@pytest.fixture
def relocated(tmp_path: Path) -> Path:
    """Copy only this composition elsewhere and prove the copy is byte-identical."""
    return iac.relocate(SOURCE, tmp_path / "consumer/container-registry")


def test_sources_are_self_contained_and_never_expose_credentials(
    relocated: Path,
) -> None:
    bicep, terraform = iac.self_contained_sources(relocated, MESSAGES)
    for forbidden in ("listCredentials", "/tokens@", "/scopeMaps@"):
        assert forbidden not in bicep + terraform, forbidden
    for name in RESTATED_DEFAULTS:
        assert name not in bicep + terraform, f"{name} restates a platform default"
    # Entra ID roles are the only registry credential in both flavours.
    for credential in ("adminUserEnabled", "anonymousPullEnabled"):
        assert f"{credential}: false" in bicep, credential
        assert re.search(rf"\b{credential}\s+= false\n", terraform), credential
    # Retention keeps its default period; only the status is set.
    assert "retentionPolicy: { status: 'enabled' }" in bicep
    assert 'retentionPolicy = { status = "enabled" }' in terraform
    declared = iac.shared_resource_types(bicep, terraform)
    assert len(declared) == 6
    assert "Microsoft.ContainerRegistry/registries@2025-11-01" in declared


def _mapping(value: object) -> dict[str, object]:
    assert isinstance(value, dict)
    return value


def _assert_roles(
    resources: Mapping[str, Mapping[str, object]], variables: Mapping[str, object]
) -> None:
    """AcrPull always goes to the app; AcrPush only to a supplied CI identity."""
    pull, push = resources["pull"], resources["push"]
    assert "condition" not in pull
    assert push["condition"] == "[not(equals(parameters('pushPrincipalId'), null()))]"
    assert (variables["acrPullRoleId"], variables["acrPushRoleId"]) == (
        ACR_PULL_ROLE,
        ACR_PUSH_ROLE,
    )
    for assignment, role in ((pull, "acrPullRoleId"), (push, "acrPushRoleId")):
        assert assignment["type"] == "Microsoft.Authorization/roleAssignments"
        properties = _mapping(assignment["properties"])
        assert f"variables('{role}')" in str(properties["roleDefinitionId"])
        assert properties["principalType"] == "ServicePrincipal"


def _assert_inputs(
    parameters: Mapping[str, Mapping[str, object]], variables: Mapping[str, object]
) -> None:
    """Parameters match the Terraform variables; guards stay in the template."""
    for required in ("location", "name", "stage", "pullPrincipalId"):
        assert "defaultValue" not in parameters[required]
    # The same limits as the Terraform validation blocks.
    assert (parameters["name"]["minLength"], parameters["name"]["maxLength"]) == (
        NAME_LENGTH
    )
    for principal in ("pullPrincipalId", "pushPrincipalId"):
        assert parameters[principal]["minLength"] == PRINCIPAL_LENGTH
        assert parameters[principal]["maxLength"] == PRINCIPAL_LENGTH
    assert parameters["pushPrincipalId"]["nullable"] is True
    assert parameters["sku"]["defaultValue"] == "Basic"
    guards.assert_guarded_parameters(parameters)
    # Guards stay in the template, so a direct deployment fails ARM validation too.
    assert iac.guarded(variables) == {
        "network",
        "checkedSku",
        "ipRanges",
        "workspaceId",
    }


def test_bicep_format_lint_build_and_examples(relocated: Path) -> None:
    folder = relocated / "bicep"
    template = json.loads(iac.clean_build(folder, _run))
    resources = template["resources"]
    by_type = {resource["type"]: resource for resource in resources.values()}
    # Two role assignments share one type; every other type appears once.
    assert len(resources) == 7
    assert len(by_type) == 6
    registry = by_type["Microsoft.ContainerRegistry/registries"]
    assert registry["sku"] == {"name": "[variables('checkedSku')]"}
    assert set(template["definitions"]["Sku"]["allowedValues"]) == {
        "Basic",
        "Standard",
        "Premium",
    }
    # Public access is disabled unless dev or test opts in; Premium then denies all
    # but the allow list. Production also enables untagged-manifest retention.
    properties = registry["properties"]
    assert properties.startswith(
        "[union(createObject('adminUserEnabled', false(), "
        "'anonymousPullEnabled', false()), "
    )
    assert "createObject('publicNetworkAccess', 'Disabled')" in properties
    assert (
        "createObject('networkRuleSet', createObject('defaultAction', 'Deny', 'ipRules'"
    ) in properties
    assert (
        "if(equals(parameters('stage'), 'prod'), createObject('policies', "
        "createObject('retentionPolicy', createObject('status', 'enabled')))"
    ) in properties
    _assert_roles(resources, template["variables"])
    guards.assert_endpoint_group(
        by_type["Microsoft.Network/privateEndpoints"], "registry"
    )
    guards.assert_diagnostics(
        by_type["Microsoft.Insights/diagnosticSettings"],
        {
            "logs": [
                {"category": "ContainerRegistryLoginEvents", "enabled": True},
                {"category": "ContainerRegistryRepositoryEvents", "enabled": True},
            ]
        },
    )
    guards.assert_production_lock(by_type["Microsoft.Authorization/locks"])
    assert set(template["outputs"]) == {"registryResourceId", "loginServer"}
    _assert_inputs(template["parameters"], template["variables"])
    iac.build_examples(folder, _run)


@pytest.mark.parametrize(
    ("pattern", "replacement", "error"),
    [
        (r"param sku = 'Premium'", "param sku = 'Standard'", "sku"),
        guards.PROD_NETWORK_EXAMPLE,
        guards.PROD_WORKSPACE_EXAMPLE,
        (r"privatelink\.azurecr\.io'", "privatelink.vaultcore.azure.net'", "network"),
    ],
)
def test_bicep_production_example_rejects_unsafe_values(
    relocated: Path, pattern: str, replacement: str, error: str
) -> None:
    example = relocated / "bicep/tests/prod.bicepparam"
    stderr = iac.rejected_example(example, _run, pattern, replacement, flags=re.DOTALL)
    assert MESSAGES[error] in stderr, stderr


def test_bicep_guards_accept_and_reject_shared_cases(relocated: Path) -> None:
    imports = (
        "requireSku",
        "requirePrivateEndpoint",
        "requirePublicAccess",
        "requireWorkspace",
    )
    iac.assert_bicep_guards(
        relocated / "bicep", _run, imports, _bicep_cases(), MESSAGES
    )


def test_terraform_sources_are_canonically_formatted(relocated: Path) -> None:
    iac.ok(_run("terraform", relocated / "terraform", "fmt", "-check", "-recursive"))


def test_terraform_variable_contract_without_provider(tmp_path: Path) -> None:
    baseline = {
        "resource_group_id": guards.NETWORK_GROUP,
        "location": "westeurope",
        "name": "sampledevacr",
        "stage": "dev",
        "pull_principal_id": PRINCIPAL,
    }
    variables = SOURCE / "terraform/variables.tf"
    cases = _terraform_cases()
    iac.assert_variable_contract(tmp_path, variables, _run, baseline, cases)


def test_terraform_full_validation_and_mock_plans(relocated: Path) -> None:
    folder = relocated / "terraform"
    iac.init_from_mirror(folder, _run)
    iac.mock_plans(folder, _run)
