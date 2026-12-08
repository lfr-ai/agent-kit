"""Offline Azure AI Search evidence from installed tools; never a deployment."""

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
    Path(__file__).resolve().parents[4] / "packages/delivery/infra/ai-search"
)
TIMEOUT_SECONDS: Final[int] = 600
PRINCIPAL: Final[str] = "00000000-0000-0000-0000-000000000000"
READER_ROLE: Final[str] = "1407120a-92aa-4202-b7e9-c0e197c71c8f"
CONTRIBUTOR_ROLE: Final[str] = "8ebe5a00-799e-43f5-93ac-243d3dce84a7"
SUBNET: Final[str] = guards.subnet("search")
ZONE: Final[str] = guards.zone("privatelink.search.windows.net")
MESSAGES: Final[dict[str, str]] = {
    "prod_replicas": (
        "Production needs replicaCount 2 or more for the read SLA; use 3 for "
        "read-write."
    ),
    "prod_network": (
        "Staging and production require privateEndpoint: an existing subnet and "
        "privatelink.search.windows.net zone."
    ),
    "network": (
        "privateEndpoint needs a subnet ARM ID and a "
        "privatelink.search.windows.net private DNS zone ARM ID."
    ),
    "prod_workspace": (
        "Staging and production require logAnalyticsWorkspaceId: an existing "
        "Log Analytics workspace for diagnostics."
    ),
    "public_stage": (
        "allowPublicNetworkAccess is only for dev or test without privateEndpoint."
    ),
    "ranges_need_public": "allowedIpRanges needs allowPublicNetworkAccess.",
    "ranges_required": (
        "allowPublicNetworkAccess needs allowedIpRanges: Azure AI Search treats "
        "an empty list as all networks."
    ),
    "ip_range": (
        "allowedIpRanges must hold IPv4 addresses or CIDR ranges, "
        "such as 203.0.113.0/24."
    ),
    "workspace_empty": "logAnalyticsWorkspaceId must be omitted or non-empty.",
}
# Platform defaults that the sources must never restate; networkRuleSet is set
# only for the explicit public opt-in.
RESTATED_DEFAULTS: Final[tuple[str, ...]] = (
    "partitionCount",
    "hostingMode",
    "authOptions",
    "encryptionWithCmk",
    "computeType",
    "dataExfiltrationProtections",
)
_PRIVATE = (SUBNET, ZONE)
_ReplicaCase = tuple[str, int | None, str | None]
# Shared positive/negative tables drive both the Bicep and Terraform guards.
REPLICA_CASES: Final[tuple[_ReplicaCase, ...]] = (
    ("dev", None, None),
    ("dev", 1, None),
    ("test", 3, None),
    ("staging", 1, None),
    ("prod", None, None),
    ("prod", 2, None),
    ("prod", 3, None),
    ("prod", 1, "prod_replicas"),
)
NETWORK_CASES: Final[guards.NetworkCases] = guards.network_cases(
    _PRIVATE,
    ZONE.replace("privatelink.search", "PrivateLink.Search"),
    ZONE.replace("search.windows", "blob.core.windows"),
)
# Azure AI Search treats an empty IP rule list as all networks, so the opt-in
# needs ranges.
PUBLIC_CASES: Final[guards.PublicCases] = guards.public_cases(
    _PRIVATE, ranges_required=True
)


def _run(name: str, workdir: Path, *arguments: str) -> subprocess.CompletedProcess[str]:
    return iac.run(name, workdir, *arguments, timeout=TIMEOUT_SECONDS)


def _bicep_cases() -> list[iac.Case]:
    return [
        *(
            (f"requireReplicas('{stage}', {json.dumps(count)})", error)
            for stage, count, error in REPLICA_CASES
        ),
        *guards.bicep_cases(NETWORK_CASES, PUBLIC_CASES, render=iac.bicep_network),
    ]


def _terraform_cases() -> list[iac.VariableCase]:
    return [
        *(
            (
                {"stage": stage, "replica_count": count}
                | (
                    guards.guarded_inputs(_PRIVATE)
                    if stage in guards.GUARDED_STAGES
                    else {}
                ),
                error and "replica_count",
            )
            for stage, count, error in REPLICA_CASES
        ),
        *guards.terraform_cases(
            NETWORK_CASES,
            PUBLIC_CASES,
            private=_PRIVATE,
            render=iac.terraform_network,
        ),
        # Bicep enforces these with native types and decorators at compile time.
        ({"indexing_principal_id": PRINCIPAL}, None),
        ({"indexing_principal_id": "app"}, "indexing_principal_id"),
        ({"indexing_principal_id": "z" * 36}, "indexing_principal_id"),
        ({"principal_id": "app"}, "principal_id"),
        ({"principal_id": "z" * 36}, "principal_id"),
        ({"replica_count": 0}, "replica_count"),
        ({"replica_count": 13}, "replica_count"),
        ({"name": "s"}, "name"),
        ({"name": "s" * 61}, "name"),
        ({"stage": "production"}, "stage"),
        ({"location": " "}, "location"),
        ({"resource_group_id": "example"}, "resource_group_id"),
    ]


@pytest.fixture
def relocated(tmp_path: Path) -> Path:
    """Copy only this composition elsewhere and prove the copy is byte-identical."""
    return iac.relocate(SOURCE, tmp_path / "consumer/ai-search")


def test_sources_are_self_contained_and_never_expose_keys(relocated: Path) -> None:
    bicep, terraform = iac.self_contained_sources(relocated, MESSAGES)
    for forbidden in ("listAdminKeys", "listQueryKeys"):
        assert forbidden not in bicep
    for name in RESTATED_DEFAULTS:
        assert name not in bicep + terraform, f"{name} restates a platform default"
    for role in (READER_ROLE, CONTRIBUTOR_ROLE):
        assert role in bicep
        assert role in terraform
    assert len(iac.shared_resource_types(bicep, terraform)) == 6
    # One named production replica floor per flavour, never a repeated literal.
    assert bicep.count("func productionMinReplicas() int => 2") == 1
    assert bicep.count("productionMinReplicas()") == 4
    assert terraform.count("production_min_replicas = 2") == 1
    assert terraform.count("local.production_min_replicas") == 2
    for literal in ("?? 2)", "? 2 :", ") < 2", "replica_count >= 2"):
        assert literal not in bicep + terraform, literal


def test_bicep_format_lint_and_examples(relocated: Path) -> None:
    folder = relocated / "bicep"
    iac.assert_bicep_clean(folder, _run)
    iac.build_examples(folder, _run)


def test_bicep_search_service_and_roles(relocated: Path) -> None:
    template = json.loads(iac.build_bicep(relocated / "bicep", _run))
    resources = template["resources"]
    assert set(resources) == {
        "search",
        "indexReader",
        "indexContributor",
        "endpoint",
        "dnsZoneGroup",
        "diagnostics",
        "protection",
    }
    search = resources["search"]
    assert search["type"] == "Microsoft.Search/searchServices"
    assert search["sku"] == {
        "name": "[if(equals(parameters('stage'), 'prod'), 'standard', 'basic')]"
    }
    assert set(search) & {"zones", "identity"} == set()
    # Production-only properties are merged in, so dev/test keep platform defaults.
    # Production defaults to the same named floor that the guard enforces.
    assert template["variables"]["replicas"] == (
        "[__bicep.requireReplicas(parameters('stage'), coalesce("
        "parameters('replicaCount'), if(equals(parameters('stage'), 'prod'), "
        "__bicep.productionMinReplicas(), null())))]"
    )
    properties = search["properties"]
    for fragment in (
        "createObject('disableLocalAuth', true())",
        "createObject('replicaCount', variables('replicas'))",
        (
            "if(equals(parameters('stage'), 'prod'), "
            "createObject('semanticSearch', 'standard'), createObject())"
        ),
        "createObject('publicNetworkAccess', 'Disabled')",
        (
            "if(parameters('allowPublicNetworkAccess'), createObject("
            "'networkRuleSet', createObject('ipRules', map("
        ),
    ):
        assert fragment in properties, fragment
    reader = resources["indexReader"]
    contributor = resources["indexContributor"]
    assert "condition" not in reader
    assert contributor["condition"] == (
        "[not(equals(parameters('indexingPrincipalId'), null()))]"
    )
    for assignment, role in ((reader, READER_ROLE), (contributor, CONTRIBUTOR_ROLE)):
        assert assignment["type"] == "Microsoft.Authorization/roleAssignments"
        assert assignment["properties"]["principalType"] == "ServicePrincipal"
        assert role in json.dumps(template["variables"])
        assert "roleDefinitions" in assignment["properties"]["roleDefinitionId"]


def test_bicep_network_operations_and_contract(relocated: Path) -> None:
    template = json.loads(iac.build_bicep(relocated / "bicep", _run))
    resources = template["resources"]
    guards.assert_endpoint_group(resources["endpoint"], "searchService")
    guards.assert_optional_endpoint(resources)
    guards.assert_diagnostics(
        resources["diagnostics"],
        {
            "logs": [{"category": "OperationLogs", "enabled": True}],
            "metrics": [{"category": "AllMetrics", "enabled": True}],
        },
    )
    guards.assert_production_lock(resources["protection"])
    assert set(template["outputs"]) == {"searchServiceId", "endpoint"}
    parameters = template["parameters"]
    for required in ("location", "name", "stage", "principalId"):
        assert {"defaultValue", "nullable"}.isdisjoint(parameters[required])
    for optional in ("indexingPrincipalId", "replicaCount", "privateEndpoint"):
        assert parameters[optional]["nullable"] is True
    guards.assert_guarded_parameters(parameters)
    # Guards stay in the template, so a direct deployment fails ARM validation too.
    assert iac.guarded(template["variables"]) == {
        "replicas",
        "network",
        "ipRanges",
        "workspaceId",
    }


@pytest.mark.parametrize(
    ("pattern", "replacement", "error"),
    [
        (r"param replicaCount = 3", "param replicaCount = 1", "prod_replicas"),
        guards.PROD_NETWORK_EXAMPLE,
        ("search.windows.net'", "blob.core.windows.net'", "network"),
        guards.PROD_WORKSPACE_EXAMPLE,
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
        "requireReplicas",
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
        "name": "sample-dev-search",
        "stage": "dev",
        "principal_id": PRINCIPAL,
    }
    variables = SOURCE / "terraform/variables.tf"
    cases = _terraform_cases()
    iac.assert_variable_contract(tmp_path, variables, _run, baseline, cases)


def test_terraform_full_validation_and_mock_plans(relocated: Path) -> None:
    folder = relocated / "terraform"
    iac.init_from_mirror(folder, _run)
    iac.mock_plans(folder, _run)
