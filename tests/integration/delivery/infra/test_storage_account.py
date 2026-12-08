"""Offline storage composition evidence; no account context, downloads or deployment."""

from __future__ import annotations

import json
from pathlib import Path
import re
from typing import TYPE_CHECKING, Final

import pytest
from tests.integration.delivery.infra import guards, iac

if TYPE_CHECKING:
    import subprocess

SOURCE: Final[Path] = (
    Path(__file__).resolve().parents[4] / "packages/delivery/infra/storage-account"
)
TIMEOUT_SECONDS: Final[int] = 900
ACCOUNT_SCOPE: Final[str] = (
    "[resourceId('Microsoft.Storage/storageAccounts', parameters('name'))]"
)
NAME_LENGTH: Final[tuple[int, int]] = (3, 24)
CONTAINER_LENGTH: Final[tuple[int, int]] = (3, 63)
PRINCIPAL_LENGTH: Final[int] = 36
PRINCIPAL: Final[str] = "00000000-0000-0000-0000-000000000000"
BLOB_CONTRIBUTOR_ROLE: Final[str] = "ba92f5b4-2d11-453d-a403-e96b0029c9fe"
RESOURCE_GROUP: Final[str] = (
    "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/example"
)
SUBNET: Final[str] = (
    f"{RESOURCE_GROUP}/providers/Microsoft.Network/virtualNetworks/example/subnets/storage"
)
ZONE: Final[str] = (
    f"{RESOURCE_GROUP}/providers/Microsoft.Network/privateDnsZones/"
    "privatelink.blob.core.windows.net"
)
WORKSPACE: Final[str] = (
    f"{RESOURCE_GROUP}/providers/Microsoft.OperationalInsights/workspaces/example"
)
ACCOUNTS: Final[str] = f"{RESOURCE_GROUP}/providers/Microsoft.Storage/storageAccounts"
# Role-assignment names asserted literally by the Terraform mocked plans.
ASSIGNMENT_NAMES: Final[dict[str, str]] = {
    f"{ACCOUNTS}/sampledevstorage": "62eb3300-6905-5524-8277-5caf485a4f5d",
    f"{ACCOUNTS}/sampleprodstorage/blobServices/default/containers/uploads": (
        "7f7ae395-db58-560e-ad5e-24f4d3476cfe"
    ),
    f"{ACCOUNTS}/sampleprodstorage/blobServices/default/containers/exports": (
        "eda4d73d-a660-53ce-8726-0f7631a43caf"
    ),
}
MESSAGES: Final[dict[str, str]] = {
    "network": (
        "Staging and production require privateEndpoint: an existing subnet and "
        "privatelink.blob.core.windows.net zone."
    ),
    "zone": (
        "privateEndpoint needs a subnet ARM ID and a "
        "privatelink.blob.core.windows.net private DNS zone ARM ID."
    ),
    "workspace": (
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
_PRIVATE = (SUBNET, ZONE)
NETWORK_CASES: Final[guards.NetworkCases] = (
    ("dev", None, None),
    ("test", _PRIVATE, None),
    ("staging", _PRIVATE, None),
    ("prod", _PRIVATE, None),
    ("prod", None, "network"),
    ("staging", None, "network"),
    ("dev", (SUBNET, ZONE.upper()), "zone"),
    ("test", (SUBNET, ""), "zone"),
    ("dev", (SUBNET, ZONE.replace("blob", "file")), "zone"),
    ("dev", (SUBNET, f"{ZONE}/extra"), "zone"),
    ("dev", (SUBNET.replace("/subnets/", "/subnet/"), ZONE), "zone"),
    ("dev", (SUBNET.rsplit("/subnets/", 1)[0], ZONE), "zone"),
)
PUBLIC_CASES: Final[guards.PublicCases] = guards.public_cases(_PRIVATE)
WORKSPACE_CASES: Final[tuple[guards.WorkspaceCase, ...]] = (
    ("dev", None, None),
    ("test", WORKSPACE, None),
    ("staging", WORKSPACE, None),
    ("prod", WORKSPACE, None),
    ("prod", None, "workspace"),
    ("staging", None, "workspace"),
    ("dev", "", "workspace_empty"),
    ("prod", "", "workspace_empty"),
)


def _run(name: str, folder: Path, *arguments: str) -> subprocess.CompletedProcess[str]:
    return iac.run_isolated(name, folder, *arguments, timeout=TIMEOUT_SECONDS)


@pytest.fixture
def relocated(tmp_path: Path) -> Path:
    """Relocate the byte-identical source closure without borrowing sibling modules."""
    return iac.relocate(SOURCE, tmp_path / "consumer/storage-account")


def test_sources_are_complete_pinned_and_entra_only(relocated: Path) -> None:
    for required in ("README.md", "REFERENCE.md", "terraform/variables.tf"):
        assert (relocated / required).is_file(), required
    bicep, terraform = iac.self_contained_sources(relocated, MESSAGES)
    assert 'provider "azapi"' not in terraform
    assert 'backend "' not in terraform
    assert "allowSharedKeyAccess: false" in bicep
    assert "allowSharedKeyAccess         = false" in terraform
    for forbidden in ("listKeys", "listAccountSas", "listServiceSas"):
        assert forbidden not in bicep + terraform
    for forbidden in ("azapi_resource_action", 'response_export_values = ["*"]'):
        assert forbidden not in terraform
    assert len(iac.shared_resource_types(bicep, terraform)) == 8
    assert BLOB_CONTRIBUTOR_ROLE in bicep
    assert BLOB_CONTRIBUTOR_ROLE in terraform
    assert terraform.count('"ServicePrincipal"') == 2
    # One named soft-delete window per flavour, used by both retention policies.
    assert bicep.count("var softDeleteRetentionDays = 30\n") == 1
    assert bicep.count("days: softDeleteRetentionDays }") == 2
    assert len(re.findall(r"\bsoft_delete_retention_days\s+= 30\n", terraform)) == 1
    assert terraform.count("days = local.soft_delete_retention_days }") == 2
    assert "days: 30 }" not in bicep
    assert "days = 30 }" not in terraform


def _assert_blob_contract(resources: dict[str, dict[str, object]]) -> None:
    account = resources["account"]
    assert account["kind"] == "StorageV2"
    assert account["sku"] == {
        "name": "[if(equals(parameters('stage'), 'prod'), 'Standard_ZRS', 'Standard_LRS')]"
    }
    properties = str(account["properties"])
    for expected in (
        "'allowSharedKeyAccess', false()",
        "'defaultToOAuthAuthentication', true()",
        "'allowBlobPublicAccess', false()",
        "'minimumTlsVersion', 'TLS1_2'",
        "'publicNetworkAccess', 'Disabled'",
        (
            "if(parameters('allowPublicNetworkAccess'), createObject('networkAcls', "
            "createObject('defaultAction', 'Deny', 'ipRules'"
        ),
    ):
        assert expected in properties
    retention = str(resources["blobService"]["properties"])
    assert "if(equals(parameters('stage'), 'prod')" in retention
    for setting in (
        "'isVersioningEnabled', true()",
        (
            "'deleteRetentionPolicy', createObject('enabled', true(), "
            "'days', variables('softDeleteRetentionDays'))"
        ),
        (
            "'containerDeleteRetentionPolicy', createObject('enabled', true(), "
            "'days', variables('softDeleteRetentionDays'))"
        ),
    ):
        assert setting in retention
    container = resources["blobContainers"]
    assert "properties" not in container
    assert container["copy"] == {
        "name": "blobContainers",
        "count": "[length(parameters('containers'))]",
    }


def _assert_private_contract(resources: dict[str, dict[str, object]]) -> None:
    endpoint = resources["endpoint"]
    assert endpoint["condition"] == "[not(equals(variables('network'), null()))]"
    assert '"groupIds": ["blob"]' in json.dumps(endpoint["properties"])
    dns = resources["dnsZoneGroup"]
    assert dns["condition"] == endpoint["condition"]
    assert "variables('network').privateDnsZoneId" in str(dns["properties"])
    diagnostics = resources["diagnostics"]
    assert diagnostics["scope"] == (
        "[resourceId('Microsoft.Storage/storageAccounts/blobServices', "
        "parameters('name'), 'default')]"
    )
    guards.assert_diagnostics(
        diagnostics,
        {
            "logs": [
                {"category": category, "enabled": True}
                for category in ("StorageRead", "StorageWrite", "StorageDelete")
            ],
            "metrics": [{"category": "Transaction", "enabled": True}],
        },
    )
    lock = resources["protection"]
    guards.assert_production_lock(lock)
    assert lock["scope"] == ACCOUNT_SCOPE


def _assert_role_contract(resources: dict[str, dict[str, object]]) -> None:
    properties = {
        "roleDefinitionId": (
            "[subscriptionResourceId('Microsoft.Authorization/roleDefinitions', "
            "variables('blobContributorRoleId'))]"
        ),
        "principalId": "[parameters('principalId')]",
        "principalType": "ServicePrincipal",
    }
    containers = resources["containerBlobContributor"]
    assert containers["type"] == "Microsoft.Authorization/roleAssignments"
    assert containers["copy"] == {
        "name": "containerBlobContributor",
        "count": "[length(parameters('containers'))]",
    }
    container_id = (
        "resourceId('Microsoft.Storage/storageAccounts/blobServices/containers', "
        "parameters('name'), 'default', parameters('containers')[copyIndex()])"
    )
    assert containers["name"] == (
        f"[guid({container_id}, parameters('principalId'), "
        "variables('blobContributorRoleId'))]"
    )
    assert containers["scope"] == f"[{container_id}]"
    assert containers["properties"] == properties
    account = resources["accountBlobContributor"]
    assert account["condition"] == "[empty(parameters('containers'))]"
    assert account["name"] == (
        "[guid(resourceId('Microsoft.Storage/storageAccounts', parameters('name')), "
        "parameters('principalId'), variables('blobContributorRoleId'))]"
    )
    assert account["scope"] == ACCOUNT_SCOPE
    assert account["properties"] == properties


def test_bicep_format_lint_build_and_examples(relocated: Path) -> None:
    folder = relocated / "bicep"
    template = json.loads(iac.clean_build(folder, _run))
    assert len(template["resources"]) == 9
    assert template["variables"]["blobContributorRoleId"] == BLOB_CONTRIBUTOR_ROLE
    assert template["variables"]["softDeleteRetentionDays"] == 30
    _assert_blob_contract(template["resources"])
    _assert_role_contract(template["resources"])
    _assert_private_contract(template["resources"])
    parameters = template["parameters"]
    assert (
        parameters["name"]["minLength"],
        parameters["name"]["maxLength"],
    ) == NAME_LENGTH
    assert parameters["containers"]["defaultValue"] == []
    assert "defaultValue" not in parameters["principalId"]
    assert parameters["principalId"]["minLength"] == PRINCIPAL_LENGTH
    assert parameters["principalId"]["maxLength"] == PRINCIPAL_LENGTH
    guards.assert_guarded_parameters(parameters)
    assert iac.guarded(template["variables"]) == {"network", "ipRanges", "workspaceId"}
    assert set(template["outputs"]) == {
        "storageAccountId",
        "blobEndpoint",
        "containerNames",
    }
    iac.build_examples(folder, _run)


def test_bicep_shared_input_guards(relocated: Path) -> None:
    imports = ("requirePrivateEndpoint", "requirePublicAccess", "requireWorkspace")
    cases = guards.bicep_cases(
        NETWORK_CASES, PUBLIC_CASES, WORKSPACE_CASES, render=iac.bicep_network
    )
    iac.assert_bicep_guards(relocated / "bicep", _run, imports, cases, MESSAGES)


def test_bicep_guid_matches_terraform_assignment_names(relocated: Path) -> None:
    # The Terraform tests assert these literal uuidv5() names; Bicep guid() must agree.
    folder = relocated / "bicep"
    fixture = folder / "names.bicepparam"
    fixture.write_text(
        "using none\n"
        + "".join(
            f"param name{index} = guid('{scope}', '{PRINCIPAL}', "
            f"'{BLOB_CONTRIBUTOR_ROLE}')\n"
            for index, scope in enumerate(ASSIGNMENT_NAMES)
        ),
        encoding="utf-8",
    )
    result = json.loads(
        iac.ok(
            _run(
                "bicep",
                folder,
                "build-params",
                fixture.name,
                "--no-restore",
                "--stdout",
            )
        )
    )
    values = json.loads(result["parametersJson"])["parameters"]
    assert [values[f"name{index}"]["value"] for index in range(len(values))] == list(
        ASSIGNMENT_NAMES.values()
    )
    tests = (relocated / "terraform/tests/storage-account.tftest.hcl").read_text(
        encoding="utf-8"
    )
    for scope, name in ASSIGNMENT_NAMES.items():
        assert f'id = "{scope}"' in tests or f'id     = "{scope}"' in tests
        assert f'"{name}"' in tests


@pytest.mark.parametrize(
    ("pattern", "replacement", "error"),
    [
        (
            r"param privateEndpoint = \{.*?\n\}",
            "param privateEndpoint = null",
            "network",
        ),
        (
            r"param logAnalyticsWorkspaceId = '[^']*'",
            "param logAnalyticsWorkspaceId = null",
            "workspace",
        ),
        (
            r"privatelink\.blob\.core\.windows\.net'",
            "privatelink.file.core.windows.net'",
            "zone",
        ),
    ],
)
def test_bicep_production_example_rejects_unsafe_inputs(
    relocated: Path, pattern: str, replacement: str, error: str
) -> None:
    example = relocated / "bicep/tests/prod.bicepparam"
    stderr = iac.rejected_example(example, _run, pattern, replacement, flags=re.DOTALL)
    assert MESSAGES[error] in stderr, stderr


def _terraform_cases() -> list[iac.VariableCase]:
    cases: list[iac.VariableCase] = [
        (
            {
                "stage": stage,
                "private_endpoint": iac.terraform_network(network),
                "log_analytics_workspace_id": WORKSPACE,
            },
            "private_endpoint" if error else None,
        )
        for stage, network, error in NETWORK_CASES
    ]
    cases.extend(
        (
            {
                "stage": stage,
                "private_endpoint": iac.terraform_network(_PRIVATE),
                "log_analytics_workspace_id": workspace,
            },
            "log_analytics_workspace_id" if error else None,
        )
        for stage, workspace, error in WORKSPACE_CASES
    )
    cases.extend(
        (
            {
                "stage": stage,
                "private_endpoint": iac.terraform_network(network),
                "allow_public_network_access": allow,
                "allowed_ip_ranges": ranges,
                "log_analytics_workspace_id": WORKSPACE,
            },
            guards.public_variable(error),
        )
        for stage, network, allow, ranges, error in PUBLIC_CASES
    )
    cases.extend(({"name": "a" * length}, None) for length in NAME_LENGTH)
    cases.extend(({"containers": ["a" * length]}, None) for length in CONTAINER_LENGTH)
    cases.extend(
        ({key: value}, key)
        for key, value in (
            ("name", "aa"),
            ("name", "a" * (NAME_LENGTH[1] + 1)),
            ("name", "Uppercase"),
            ("name", "has-hyphen"),
            ("containers", ["aa"]),
            ("containers", ["a" * (CONTAINER_LENGTH[1] + 1)]),
            ("containers", ["UPPER"]),
            ("containers", ["-prefix"]),
            ("containers", ["suffix-"]),
            ("containers", ["two--hyphens"]),
            ("containers", ["duplicate", "duplicate"]),
            ("stage", "production"),
            ("location", " "),
            ("resource_group_id", "example"),
            ("principal_id", "not-a-guid"),
            ("principal_id", PRINCIPAL + "0"),
            ("principal_id", "z" * 36),
        )
    )
    return cases


def test_terraform_variable_contract_without_provider(tmp_path: Path) -> None:
    baseline = {
        "resource_group_id": RESOURCE_GROUP,
        "location": "westeurope",
        "name": "sampledevstorage",
        "stage": "dev",
        "principal_id": PRINCIPAL,
    }
    variables = SOURCE / "terraform/variables.tf"
    cases = _terraform_cases()
    iac.assert_variable_contract(tmp_path, variables, _run, baseline, cases)


def test_terraform_sources_are_canonically_formatted(relocated: Path) -> None:
    iac.ok(_run("terraform", relocated / "terraform", "fmt", "-check", "-recursive"))


@pytest.fixture
def initialized_terraform(relocated: Path) -> Path:
    """Initialize a relocated module from the existing provider mirror only."""
    folder = relocated / "terraform"
    iac.init_from_mirror(
        folder, _run, "-get=false", reason=iac.CACHED_MIRROR_SKIP_REASON
    )
    return folder


def test_terraform_lock_depends_on_every_protected_child(
    initialized_terraform: Path,
) -> None:
    # Native configuration graph, not a mock-plan assertion. Terraform destroys
    # dependants before their dependencies; reachability excludes sibling races.
    graph = iac.ok(_run("terraform", initialized_terraform, "graph"))
    dependencies = iac.dependencies(graph, "azapi_resource.protection")
    protected = {
        "azapi_resource.account",
        "azapi_resource.blob_service",
        "azapi_resource.container",
        "azapi_resource.container_blob_contributor",
        "azapi_resource.account_blob_contributor",
        "azapi_resource.diagnostics",
    }
    assert protected <= dependencies, (
        f"Lock lacks dependency paths to {sorted(protected - dependencies)}; "
        f"destroy can race the inherited deletion lock.\n{graph}"
    )


def test_terraform_full_validation_and_mock_plans(
    initialized_terraform: Path,
) -> None:
    output = iac.mock_plans(initialized_terraform, _run)
    assert "Success! 8 passed, 0 failed." in output, output
