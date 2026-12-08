"""Offline PostgreSQL flexible server evidence from installed tools; never a deployment."""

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
    Path(__file__).resolve().parents[4] / "packages/delivery/infra/postgresql"
)
TIMEOUT_SECONDS: Final[int] = 600
PRINCIPAL: Final[str] = "00000000-0000-0000-0000-000000000000"
SUBNET: Final[str] = guards.subnet("postgresql")
ZONE: Final[str] = guards.zone("privatelink.postgres.database.azure.com")
MESSAGES: Final[dict[str, str]] = {
    "prod_sku": (
        "Production needs a GeneralPurpose or MemoryOptimized sku; Burstable has "
        "no zone-redundant high availability."
    ),
    "prod_network": (
        "Staging and production require privateEndpoint: an existing subnet and "
        "privatelink.postgres.database.azure.com zone."
    ),
    "network": (
        "privateEndpoint needs a subnet ARM ID and a "
        "privatelink.postgres.database.azure.com private DNS zone ARM ID."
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
# Platform defaults that the sources must never restate.
RESTATED_DEFAULTS: Final[tuple[str, ...]] = (
    "createMode",
    "backupRetentionDays",
    "availabilityZone",
    "maintenanceWindow",
    "charset",
    "collation",
    "replicationRole",
    "dataEncryption",
    "Premium_LRS",
)
# Password authentication stays off: no login, password or secret is ever declared.
PASSWORD_FIELDS: Final[tuple[str, ...]] = (
    r"\badministratorLogin",
    r"@secure\(",
    r"\bsensitive\s*=",
)
# Transport security is pinned in every stage instead of left to server defaults.
TLS_SETTINGS: Final[dict[str, str]] = {
    "require_secure_transport": "on",
    "ssl_min_protocol_version": "TLSv1.2",
}
TERRAFORM_RESOURCE: Final[re.Pattern[str]] = re.compile(
    r'^resource "[^"]+" "(?P<name>[^"]+)" \{\n.*?^\}', re.MULTILINE | re.DOTALL
)
_PRIVATE = (SUBNET, ZONE)
_StageCase = tuple[str, str, str | None]
# Shared positive/negative tables drive both the Bicep and Terraform guards.
SKU_CASES: Final[tuple[_StageCase, ...]] = (
    ("dev", "Burstable", None),
    ("test", "Burstable", None),
    ("staging", "Burstable", None),
    ("dev", "GeneralPurpose", None),
    ("prod", "GeneralPurpose", None),
    ("prod", "MemoryOptimized", None),
    ("prod", "Burstable", "prod_sku"),
)
NETWORK_CASES: Final[guards.NetworkCases] = guards.network_cases(
    _PRIVATE,
    ZONE.replace("privatelink.postgres", "PrivateLink.Postgres"),
    ZONE.replace("postgres.database", "database.windows"),
    ZONE.replace("/privatelink.", "/example."),
)
PUBLIC_CASES: Final[guards.PublicCases] = guards.public_cases(_PRIVATE)


def _run(name: str, workdir: Path, *arguments: str) -> subprocess.CompletedProcess[str]:
    return iac.run(name, workdir, *arguments, timeout=TIMEOUT_SECONDS)


def _bicep_cases() -> list[iac.Case]:
    return [
        *(
            (f"requireSku('{stage}', {{ name: 'Standard_X', tier: '{tier}' }})", error)
            for stage, tier, error in SKU_CASES
        ),
        *guards.bicep_cases(NETWORK_CASES, PUBLIC_CASES, render=iac.bicep_network),
    ]


def _terraform_cases() -> list[iac.VariableCase]:
    guarded = guards.guarded_inputs(_PRIVATE)
    administrator = {"object_id": PRINCIPAL, "name": "db-admins", "type": "Group"}
    return [
        *(
            (
                {"stage": stage, "sku": {"name": "Standard_X", "tier": tier}}
                | (guarded if stage in guards.GUARDED_STAGES else {}),
                error and "sku",
            )
            for stage, tier, error in SKU_CASES
        ),
        *guards.terraform_cases(
            NETWORK_CASES,
            PUBLIC_CASES,
            private=_PRIVATE,
            render=iac.terraform_network,
        ),
        # Bicep enforces these with native types and decorators at compile time.
        ({"stage": "prod"} | guarded | {"sku": None}, None),
        ({"sku": {"name": "Standard_X", "tier": "Basic"}}, "sku"),
        ({"administrator": administrator | {"object_id": "app"}}, "administrator"),
        ({"administrator": administrator | {"object_id": "z" * 36}}, "administrator"),
        ({"administrator": administrator | {"name": ""}}, "administrator"),
        ({"administrator": administrator | {"type": "Unknown"}}, "administrator"),
        ({"storage_size_gb": 16}, "storage_size_gb"),
        ({"storage_size_gb": 32.5}, "storage_size_gb"),
        ({"storage_size_gb": 64}, None),
        ({"database_name": ""}, "database_name"),
        ({"database_name": "d" * 64}, "database_name"),
        ({"name": "pg"}, "name"),
        ({"name": "p" * 64}, "name"),
        ({"stage": "production"}, "stage"),
        ({"location": " "}, "location"),
        ({"resource_group_id": "example"}, "resource_group_id"),
    ]


@pytest.fixture
def relocated(tmp_path: Path) -> Path:
    """Copy only this composition elsewhere and prove the copy is byte-identical."""
    return iac.relocate(SOURCE, tmp_path / "consumer/postgresql")


def test_sources_are_self_contained_and_never_use_passwords(relocated: Path) -> None:
    bicep, terraform = iac.self_contained_sources(relocated, MESSAGES)
    for pattern in PASSWORD_FIELDS:
        assert not re.search(pattern, bicep + terraform), pattern
    for name in RESTATED_DEFAULTS:
        assert name not in bicep + terraform, f"{name} restates a platform default"
    assert len(iac.shared_resource_types(bicep, terraform)) == 9


def test_bicep_format_lint_and_examples(relocated: Path) -> None:
    folder = relocated / "bicep"
    iac.assert_bicep_clean(folder, _run)
    iac.build_examples(folder, _run)


def test_bicep_server_admin_and_database(relocated: Path) -> None:
    resources = json.loads(iac.build_bicep(relocated / "bicep", _run))["resources"]
    assert set(resources) == {
        "server",
        "requireSecureTransport",
        "minimumTlsVersion",
        "entraAdmin",
        "database",
        "allowedExtensions",
        "firewallRules",
        "endpoint",
        "dnsZoneGroup",
        "diagnostics",
        "protection",
    }
    server = resources["server"]
    assert server["type"] == "Microsoft.DBforPostgreSQL/flexibleServers"
    assert server["sku"] == "[variables('compute')]"
    assert set(server) & {"zones", "identity"} == set()
    # Production-only properties are merged in, so dev/test keep platform defaults.
    properties = server["properties"]
    for fragment in (
        "'version', '18'",
        "'activeDirectoryAuth', 'Enabled', 'passwordAuth', 'Disabled'",
        "'storageSizeGB', parameters('storageSizeGB'), 'autoGrow', 'Enabled'",
        (
            "'network', createObject('publicNetworkAccess', "
            "if(parameters('allowPublicNetworkAccess'), 'Enabled', 'Disabled'))"
        ),
        (
            "if(equals(parameters('stage'), 'prod'), createObject('highAvailability', "
            "createObject('mode', 'ZoneRedundant'), 'backup', "
            "createObject('geoRedundantBackup', 'Enabled')), createObject())"
        ),
    ):
        assert fragment in properties, fragment
    admin = resources["entraAdmin"]
    assert admin["name"].endswith("parameters('administrator').objectId)]")
    assert set(admin["properties"]) == {"principalName", "principalType", "tenantId"}
    # TLS is pinned in every stage, one parameter at a time, before the administrator.
    for symbol, setting in (
        ("requireSecureTransport", "require_secure_transport"),
        ("minimumTlsVersion", "ssl_min_protocol_version"),
    ):
        configuration = resources[symbol]
        assert "condition" not in configuration
        assert configuration["name"].endswith(f"'{setting}')]")
        assert configuration["properties"] == {
            "value": TLS_SETTINGS[setting],
            "source": "user-override",
        }
    assert "requireSecureTransport" in resources["minimumTlsVersion"]["dependsOn"]
    assert "minimumTlsVersion" in admin["dependsOn"]
    # Server operations are serialized: administrator, then database, then endpoint.
    assert "entraAdmin" in resources["database"]["dependsOn"]
    assert "properties" not in resources["database"]
    assert "database" in resources["endpoint"]["dependsOn"]
    extensions = resources["allowedExtensions"]
    assert extensions["condition"] == "[not(empty(parameters('extensions')))]"
    assert extensions["name"].endswith("'azure.extensions')]")
    assert extensions["properties"] == {
        "value": "[join(parameters('extensions'), ',')]",
        "source": "user-override",
    }
    assert "database" in extensions["dependsOn"]
    assert "allowedExtensions" in resources["endpoint"]["dependsOn"]
    # Firewall rules exist only for the validated dev/test allow list, one at a time.
    rules = resources["firewallRules"]
    assert rules["copy"]["count"] == "[length(variables('ipRanges'))]"
    assert rules["copy"]["mode"] == "serial"
    assert rules["copy"]["batchSize"] == 1
    assert "allowedExtensions" in rules["dependsOn"]


def test_bicep_network_operations_and_contract(relocated: Path) -> None:
    template = json.loads(iac.build_bicep(relocated / "bicep", _run))
    resources = template["resources"]
    guards.assert_endpoint_group(resources["endpoint"], "postgresqlServer")
    guards.assert_optional_endpoint(resources)
    guards.assert_diagnostics(
        resources["diagnostics"],
        {
            "logs": [{"category": "PostgreSQLLogs", "enabled": True}],
            "metrics": [{"category": "AllMetrics", "enabled": True}],
        },
    )
    guards.assert_production_lock(resources["protection"])
    assert set(template["outputs"]) == {"serverId", "fqdn", "databaseName"}
    parameters = template["parameters"]
    for required in ("location", "name", "stage", "administrator", "databaseName"):
        assert {"defaultValue", "nullable"}.isdisjoint(parameters[required])
    assert parameters["sku"]["nullable"] is True
    guards.assert_guarded_parameters(parameters)
    assert parameters["extensions"]["defaultValue"] == []
    # The smallest Premium SSD size is a named, overridable default, not a literal.
    assert parameters["storageSizeGB"]["type"] == "int"
    assert parameters["storageSizeGB"]["defaultValue"] == 32
    assert parameters["storageSizeGB"]["minValue"] == 32
    # Guards stay in the template, so a direct deployment fails ARM validation too.
    assert iac.guarded(template["variables"]) == {
        "compute",
        "network",
        "ipRanges",
        "workspaceId",
    }


@pytest.mark.parametrize(
    ("pattern", "replacement", "error"),
    [
        ("'GeneralPurpose'", "'Burstable'", "prod_sku"),
        guards.PROD_NETWORK_EXAMPLE,
        ("postgres.database.azure.com'", "database.windows.net'", "network"),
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


def test_terraform_pins_transport_security_without_provider() -> None:
    """Provider-free pin; the mocked plans assert the same values."""
    main = (SOURCE / "terraform/main.tf").read_text(encoding="utf-8")
    blocks = {
        match["name"]: match.group(0) for match in TERRAFORM_RESOURCE.finditer(main)
    }
    resources = {
        "require_secure_transport": "require_secure_transport",
        "minimum_tls_version": "ssl_min_protocol_version",
    }
    for resource, setting in resources.items():
        block = blocks[resource]
        assert re.search(rf'^\s*name\s*=\s*"{setting}"$', block, re.MULTILINE)
        assert re.search(r"parent_id\s*=\s*azapi_resource\.server\.id", block)
        assert f'value = "{TLS_SETTINGS[setting]}", source = "user-override"' in block
        assert not re.search(r"^\s*(count|for_each)\s*=", block, re.MULTILINE)
    # One server operation at a time: secure transport, minimum version, administrator.
    for dependent, prerequisite in (
        ("minimum_tls_version", "require_secure_transport"),
        ("administrator", "minimum_tls_version"),
    ):
        dependency = rf"depends_on\s*=\s*\[azapi_update_resource\.{prerequisite}\]"
        assert re.search(dependency, blocks[dependent]), dependent


def test_terraform_variable_contract_without_provider(tmp_path: Path) -> None:
    baseline = {
        "resource_group_id": guards.NETWORK_GROUP,
        "location": "westeurope",
        "name": "sample-dev-pg",
        "stage": "dev",
        "administrator": {"object_id": PRINCIPAL, "name": "db-admins", "type": "Group"},
        "database_name": "app",
    }
    variables = SOURCE / "terraform/variables.tf"
    cases = _terraform_cases()
    iac.assert_variable_contract(tmp_path, variables, _run, baseline, cases)


def test_terraform_full_validation_and_mock_plans(relocated: Path) -> None:
    folder = relocated / "terraform"
    iac.init_from_mirror(folder, _run)
    iac.mock_plans(folder, _run)
