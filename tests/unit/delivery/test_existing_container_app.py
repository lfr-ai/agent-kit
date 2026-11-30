"""Contract tests for updating an existing Container App without provisioning infrastructure."""

from __future__ import annotations

from typing import TYPE_CHECKING, Final

from delivery_tools.catalog import ROOT, parameters
from delivery_tools.documents import mapping, read_catalog_yaml, read_yaml

if TYPE_CHECKING:
    from pathlib import Path

REPOSITORY: Final[Path] = ROOT.parents[1]
GITHUB: Final[Path] = (
    REPOSITORY / ".github/workflows/delivery-existing-container-app.yml"
)
ADO: Final[Path] = ROOT / "azure-devops/extends/azure-existing-container-app.yml"


def _named_steps(job: dict[str, object]) -> list[dict[str, object]]:
    steps = job["steps"]
    assert isinstance(steps, list)
    return [mapping(step) for step in steps]


def _github_scripts(path: Path = GITHUB) -> dict[str, str]:
    workflow = read_catalog_yaml(path)
    jobs = mapping(workflow["jobs"])
    job = mapping(jobs["deploy"])
    return {
        str(step["name"]): str(step["run"])
        for step in _named_steps(job)
        if "run" in step
    }


def test_github_contract_is_explicit_pinned_and_environment_gated() -> None:
    workflow = read_catalog_yaml(GITHUB)
    call = mapping(mapping(workflow["on"])["workflow_call"])
    inputs = mapping(call["inputs"])
    assert set(inputs) == {
        "environment",
        "runs-on",
        "registry",
        "resource-group",
        "container-app",
        "image",
        "client-id",
        "health-url",
    }
    assert all(mapping(value)["required"] is True for value in inputs.values())
    assert "secrets" not in call

    job = mapping(mapping(workflow["jobs"])["deploy"])
    assert job["environment"] == {"name": "${{ inputs.environment }}"}
    assert job["if"] == (
        "github.ref == 'refs/heads/main' && github.event_name != 'pull_request' "
        "&& github.event_name != 'pull_request_target'"
    )
    assert job["runs-on"] == "${{ inputs.runs-on }}"
    assert job["permissions"] == {"contents": "read", "id-token": "write"}
    assert workflow["permissions"] == {"contents": "read"}
    assert workflow["concurrency"] == {
        "group": "delivery-existing-container-app-${{ inputs.environment }}"
    }
    steps = _named_steps(job)
    assert [step.get("name") for step in steps] == [
        "Validate inputs",
        "Azure login",
        "Verify target and update image",
        "Check health",
    ]
    assert steps[1]["uses"] == ("azure/login@a641126d1b8aa4d1fa005f4f92df94a3a4c4c906")
    assert mapping(steps[1]["with"])["client-id"] == "${{ inputs.client-id }}"


def test_github_validates_before_login_and_only_updates_existing_image() -> None:
    scripts = _github_scripts()
    validation = scripts["Validate inputs"]
    for requirement in (
        "refs/heads/main",
        "pull_request",
        "ACR_LOGIN_SERVER",
        "image_registry",
        "RESOURCE_GROUP",
        "CONTAINER_APP",
        "HEALTH_URL",
        "CLIENT_ID",
        "AZURE_TENANT_ID",
        "AZURE_SUBSCRIPTION_ID",
        "sha256:[0-9a-f]{64}",
        "guid_pattern",
        "AZURE_CONFIG_DIR=${RUNNER_TEMP}/azure-cli",
    ):
        assert requirement in validation
    assert '-n "$CLIENT_ID"' not in validation

    update = scripts["Verify target and update image"]
    assert "az containerapp show" in update
    assert "activeRevisionsMode" in update
    assert '[[ "${mode,,}" == single ]]' in update
    assert "az containerapp update" in update
    assert '--image "$IMAGE"' in update
    assert "az containerapp create" not in update
    assert "az containerapp revision" not in update
    assert "--identity" not in update
    assert "--registry" not in update

    health = scripts["Check health"]
    assert "--max-time 10" in health
    assert "HEALTH_RETRIES" in health
    assert "2[0-9][0-9]" in health
    assert "--location" not in update


def test_ado_contract_uses_protected_environment_wif_and_serialized_main_deploy() -> (
    None
):
    document = read_yaml(ADO)
    contract = parameters(document)
    for required in (
        "environmentName",
        "registry",
        "resourceGroup",
        "containerApp",
        "image",
        "healthUrl",
    ):
        assert contract[required]["required"] is True
    assert contract["serviceConnection"]["default"] == "azure-deploy-{environment}"
    assert contract["serviceConnection"]["required"] is False
    assert contract["pool"]["default"] == "hosted"
    assert contract["deployBranch"]["default"] == "refs/heads/main"

    stages = document["stages"]
    assert isinstance(stages, list)
    stage = mapping(stages[0])
    assert stage["lockBehavior"] == "sequential"
    condition = " ".join(str(stage["condition"]).split())
    assert "refs/heads/main" in condition
    assert "PullRequest" in condition
    pool = mapping(stage["pool"])
    assert "${{ if eq(parameters.pool, 'hosted') }}" in pool
    jobs = stage["jobs"]
    assert isinstance(jobs, list)
    deployment = mapping(jobs[0])
    assert deployment["environment"] == "${{ parameters.environmentName }}"
    run_once = mapping(mapping(deployment["strategy"])["runOnce"])
    steps = _named_steps(mapping(run_once["deploy"]))
    assert steps[0]["checkout"] == "none"
    assert steps[1]["displayName"] == "Validate deployment inputs"
    ado_validation = str(steps[1]["bash"])
    assert "azure-deploy-${ENVIRONMENT}" not in ado_validation
    assert "[[ \"$SERVICE_CONNECTION_NAMING\" == *'{environment}'* ]]" in ado_validation
    assert (
        '[[ "$SERVICE_CONNECTION" == '
        "\"${SERVICE_CONNECTION_NAMING//'{environment}'/$ENVIRONMENT}\" ]]"
    ) in ado_validation
    resolved = (
        "${{ replace(parameters.serviceConnection, "
        "'{environment}', parameters.environmentName) }}"
    )
    validation_env = mapping(steps[1]["env"])
    assert validation_env["SERVICE_CONNECTION_NAMING"] == (
        "${{ parameters.serviceConnection }}"
    )
    assert validation_env["SERVICE_CONNECTION"] == resolved
    assert steps[2]["task"] == "AzureCLI@2"
    assert mapping(steps[2]["inputs"])["azureSubscription"] == resolved
    assert mapping(steps[2]["inputs"])["addSpnToEnvironment"] is False


def test_ado_and_github_never_provision_and_bound_readiness() -> None:
    github = "\n".join(_github_scripts().values())
    ado = ADO.read_text(encoding="utf-8")
    for text in (github, ado):
        assert "az containerapp create" not in text
        assert "az identity" not in text
        assert "az role assignment" not in text
        assert "terraform" not in text.lower()
        assert "bicep" not in text.lower()
        assert "az containerapp update" in text
        assert "sha256:[0-9a-f]{64}" in text
        assert "--max-time 10" in text
        assert "2[0-9][0-9]" in text


def test_deploy_guide_covers_ownership_revision_mode_and_role_mode_caveat() -> None:
    guide = (ROOT / "docs/deploy.md").read_text(encoding="utf-8")
    for evidence in (
        "single-revision",
        "does not render or run IaC",
        "not rollback automation",
        "ABAC",
        "Container Apps Contributor",
        "workload identity federation",
        "AcrPush",
        "AcrPull",
        "in-network runner",
        "image-pull identity",
    ):
        assert evidence.lower() in guide.lower()
