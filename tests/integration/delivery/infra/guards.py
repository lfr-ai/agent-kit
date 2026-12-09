"""Shared private-endpoint, public-access and workspace guard cases and checks.

Every private PaaS composition guards the same three inputs with the same
message keys: ``requirePrivateEndpoint``, ``requirePublicAccess`` and
``requireWorkspace`` in Bicep, and ``private_endpoint``,
``allow_public_network_access``/``allowed_ip_ranges`` and
``log_analytics_workspace_id`` in Terraform. The tables below feed both.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Final

from tests.integration.delivery.infra import iac

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping, Sequence

type NetworkCase[N] = tuple[str, N | None, str | None]
type PublicCase[N] = tuple[str, N | None, bool, list[str], str | None]
type WorkspaceCase = tuple[str, str | None, str | None]
type NetworkCases = tuple[NetworkCase[iac.Network], ...]
type PublicCases = tuple[PublicCase[iac.Network], ...]

SUBSCRIPTION: Final[str] = "/subscriptions/00000000-0000-0000-0000-000000000000"
NETWORK_GROUP: Final[str] = f"{SUBSCRIPTION}/resourceGroups/network"
WORKSPACE: Final[str] = (
    f"{SUBSCRIPTION}/resourceGroups/monitoring"
    "/providers/Microsoft.OperationalInsights/workspaces/example"
)
STAGES: Final[list[str]] = ["dev", "test", "staging", "prod"]
# Staging and production require a private endpoint and a workspace.
GUARDED_STAGES: Final[tuple[str, ...]] = ("staging", "prod")
WORKSPACE_CASES: Final[tuple[WorkspaceCase, ...]] = (
    ("dev", None, None),
    ("test", WORKSPACE, None),
    ("staging", WORKSPACE, None),
    ("prod", WORKSPACE, None),
    ("prod", None, "prod_workspace"),
    ("staging", None, "prod_workspace"),
    ("dev", "", "workspace_empty"),
    ("prod", "", "workspace_empty"),
)
# Production examples must fail without their endpoint or workspace.
PROD_NETWORK_EXAMPLE: Final[tuple[str, str, str]] = (
    r"param privateEndpoint = \{.*?\n\}",
    "param privateEndpoint = null",
    "prod_network",
)
PROD_WORKSPACE_EXAMPLE: Final[tuple[str, str, str]] = (
    r"param logAnalyticsWorkspaceId = '[^']*'",
    "param logAnalyticsWorkspaceId = null",
    "prod_workspace",
)
_ENDPOINT_CONDITION = "[not(equals(variables('network'), null()))]"
_WORKSPACE_CONDITION = "[not(equals(variables('workspaceId'), null()))]"


def subnet(name: str) -> str:
    """Return the ARM ID of a subnet in the shared example network."""
    return (
        f"{NETWORK_GROUP}/providers/Microsoft.Network/virtualNetworks/example"
        f"/subnets/{name}"
    )


def zone(name: str) -> str:
    """Return the ARM ID of a private DNS zone in the shared network group."""
    return f"{NETWORK_GROUP}/providers/Microsoft.Network/privateDnsZones/{name}"


def network_cases(
    private: iac.Network, *wrong_zones: str, empty_zone_stage: str = "dev"
) -> tuple[NetworkCase[iac.Network], ...]:
    """Return the private-endpoint cases for one subnet and zone.

    Args:
        private (iac.Network): The valid subnet and private DNS zone.
        *wrong_zones (str): Module-specific zone IDs that must be rejected.
        empty_zone_stage (str): Stage that tries an empty zone ID.

    Returns:
        tuple[NetworkCase[iac.Network], ...]: Stage, endpoint and message key.
    """
    subnet_id, zone_id = private
    return (
        ("dev", None, None),
        ("test", private, None),
        ("staging", private, None),
        ("prod", private, None),
        ("prod", None, "prod_network"),
        ("staging", None, "prod_network"),
        *(("dev", (subnet_id, wrong), "network") for wrong in wrong_zones),
        ("dev", (subnet_id, f"{zone_id}/extra"), "network"),
        (empty_zone_stage, (subnet_id, ""), "network"),
        ("dev", (subnet_id.replace("/subnets/", "/subnet/"), zone_id), "network"),
        ("dev", (subnet_id.rsplit("/subnets/", 1)[0], zone_id), "network"),
    )


def public_cases[N](
    private: N, *, ranges_required: bool = False
) -> tuple[PublicCase[N], ...]:
    """Return the public-access cases around one valid private endpoint.

    Args:
        private (N): A valid private endpoint, in the module's own shape.
        ranges_required (bool): Whether the service reads an empty IP rule list
            as all networks, so the public opt-in needs ranges.

    Returns:
        tuple[PublicCase[N], ...]: Stage, endpoint, opt-in, ranges and message key.
    """
    ranges = ["203.0.113.0/24"] if ranges_required else []
    required: tuple[PublicCase[N], ...] = (
        (("test", None, True, [], "ranges_required"),) if ranges_required else ()
    )
    return (
        ("dev", None, False, [], None),
        ("test", None, True, ["198.51.100.7"] if ranges_required else [], None),
        ("dev", None, True, ["203.0.113.0/24", "198.51.100.7"], None),
        *required,
        ("prod", private, True, ranges, "public_stage"),
        ("staging", private, True, ranges, "public_stage"),
        ("dev", private, True, ranges, "public_stage"),
        ("dev", None, False, ["203.0.113.0/24"], "ranges_need_public"),
        ("dev", None, True, ["203.0.113"], "ip_range"),
        ("test", None, True, ["203.0.113.0/"], "ip_range"),
        ("dev", None, True, ["2001:db8::/32"], "ip_range"),
    )


def bicep_string(value: str | None) -> str:
    """Return a Bicep string literal, or ``null``."""
    return "null" if value is None else f"'{value}'"


def bicep_cases[N](
    networks: Sequence[NetworkCase[N]],
    publics: Sequence[PublicCase[N]],
    workspaces: Sequence[WorkspaceCase] = WORKSPACE_CASES,
    *,
    render: Callable[[N | None], str],
) -> list[iac.Case]:
    """Return the shared guard tables as Bicep guard calls.

    Args:
        networks (Sequence[NetworkCase[N]]): Private-endpoint cases.
        publics (Sequence[PublicCase[N]]): Public-access cases.
        workspaces (Sequence[WorkspaceCase]): Workspace cases.
        render (Callable[[N | None], str]): Bicep literal for an endpoint.

    Returns:
        list[iac.Case]: Bicep expressions and their message key or None.
    """
    return [
        *(
            (f"requirePrivateEndpoint('{stage}', {render(network)})", error)
            for stage, network, error in networks
        ),
        *(
            (
                (
                    f"requirePublicAccess('{stage}', "
                    f"{str(network is not None).lower()}, "
                    f"{str(allow).lower()}, {ranges!r})"
                ),
                error,
            )
            for stage, network, allow, ranges, error in publics
        ),
        *(
            (f"requireWorkspace('{stage}', {bicep_string(workspace)})", error)
            for stage, workspace, error in workspaces
        ),
    ]


def public_variable(error: str | None) -> str | None:
    """Return the Terraform variable that a public-access error key rejects."""
    if error is None:
        return None
    if error == "public_stage":
        return "allow_public_network_access"
    return "allowed_ip_ranges"


def terraform_cases[N](
    networks: Sequence[NetworkCase[N]],
    publics: Sequence[PublicCase[N]],
    workspaces: Sequence[WorkspaceCase] = WORKSPACE_CASES,
    *,
    private: N,
    render: Callable[[N | None], object],
    common: Mapping[str, object] | None = None,
) -> list[iac.VariableCase]:
    """Return the shared guard tables as Terraform variable cases.

    Guarded stages add the other required input so only one guard fails.

    Args:
        networks (Sequence[NetworkCase[N]]): Private-endpoint cases.
        publics (Sequence[PublicCase[N]]): Public-access cases.
        workspaces (Sequence[WorkspaceCase]): Workspace cases.
        private (N): A valid private endpoint for the workspace cases.
        render (Callable[[N | None], object]): Terraform value for an endpoint.
        common (Mapping[str, object] | None): Inputs every case adds.

    Returns:
        list[iac.VariableCase]: Overrides and the variable that must fail.
    """
    shared = dict(common or {})
    endpoint = {"private_endpoint": render(private)}

    def diagnostics(stage: str) -> dict[str, object]:
        return (
            {"log_analytics_workspace_id": WORKSPACE} if stage in GUARDED_STAGES else {}
        )

    return [
        *(
            (
                {"stage": stage, "private_endpoint": render(network)}
                | shared
                | diagnostics(stage),
                error and "private_endpoint",
            )
            for stage, network, error in networks
        ),
        *(
            (
                {
                    "stage": stage,
                    "private_endpoint": render(network),
                    "allow_public_network_access": allow,
                    "allowed_ip_ranges": ranges,
                }
                | shared
                | diagnostics(stage),
                public_variable(error),
            )
            for stage, network, allow, ranges, error in publics
        ),
        *(
            (
                {"stage": stage, "log_analytics_workspace_id": workspace}
                | shared
                | (endpoint if stage in GUARDED_STAGES else {}),
                error and "log_analytics_workspace_id",
            )
            for stage, workspace, error in workspaces
        ),
    ]


def guarded_inputs(private: iac.Network) -> dict[str, object]:
    """Return the Terraform endpoint and workspace that guarded stages need."""
    return {
        "private_endpoint": iac.terraform_network(private),
        "log_analytics_workspace_id": WORKSPACE,
    }


def assert_endpoint_group(endpoint: Mapping[str, object], group_id: str) -> None:
    """Assert the private endpoint connects to one sub-resource group."""
    properties = endpoint["properties"]
    assert isinstance(properties, dict)
    connection = properties["privateLinkServiceConnections"][0]
    assert connection["properties"]["groupIds"] == [group_id]


def assert_optional_endpoint(resources: Mapping[str, Mapping[str, object]]) -> None:
    """Assert the endpoint and its DNS zone group exist only with a network."""
    for optional in ("endpoint", "dnsZoneGroup"):
        assert resources[optional]["condition"] == _ENDPOINT_CONDITION


def assert_diagnostics(
    diagnostics: Mapping[str, object], properties: Mapping[str, object]
) -> None:
    """Assert diagnostics exist only with a workspace and send these properties."""
    assert diagnostics["condition"] == _WORKSPACE_CONDITION
    assert diagnostics["properties"] == {
        "workspaceId": "[variables('workspaceId')]",
        **properties,
    }


def assert_production_lock(lock: Mapping[str, object]) -> None:
    """Assert a CanNotDelete lock that exists only in production."""
    assert lock["properties"] == {"level": "CanNotDelete"}
    assert lock["condition"] == "[equals(parameters('stage'), 'prod')]"


def assert_guarded_parameters(parameters: Mapping[str, Mapping[str, object]]) -> None:
    """Assert the stage, endpoint, public-access and workspace parameters."""
    assert parameters["stage"]["allowedValues"] == STAGES
    assert parameters["privateEndpoint"]["nullable"] is True
    assert parameters["allowPublicNetworkAccess"]["defaultValue"] is False
    assert parameters["allowedIpRanges"]["defaultValue"] == []
    # Omitted means no diagnostics; an empty string is rejected, never "absent".
    workspace_parameter = parameters["logAnalyticsWorkspaceId"]
    assert workspace_parameter["nullable"] is True
    assert workspace_parameter["minLength"] == 1
    assert "defaultValue" not in workspace_parameter


def assert_account_network_and_protection(
    resources: Mapping[str, Mapping[str, object]],
    diagnostics: Mapping[str, object],
) -> None:
    """Assert a Cognitive Services account's optional endpoint, logs and lock.

    Args:
        resources (Mapping[str, Mapping[str, object]]): Compiled resources.
        diagnostics (Mapping[str, object]): Expected diagnostic properties other
            than the workspace.
    """
    assert resources["endpoint"]["properties"] == {
        "subnet": {"id": "[variables('network').subnetId]"},
        "privateLinkServiceConnections": [
            {
                "name": "[parameters('name')]",
                "properties": {
                    "privateLinkServiceId": (
                        "[resourceId('Microsoft.CognitiveServices/accounts', "
                        "parameters('name'))]"
                    ),
                    "groupIds": ["account"],
                },
            }
        ],
    }
    assert_optional_endpoint(resources)
    assert_diagnostics(resources["diagnostics"], diagnostics)
    lock = resources["protection"]
    assert_production_lock(lock)
    assert "scope" in lock
