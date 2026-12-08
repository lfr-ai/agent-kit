"""Rendered contracts for deploying an API to an already provisioned Container App."""

from pathlib import Path
import re

from copier import Settings
import pytest
from tests.integration.starter.rendering import Renders
import yaml

_COMMIT = "1234567890abcdef1234567890abcdef12345678"


def _render(
    renders: Renders,
    *,
    ci: str,
    deployment_target: str | None = None,
    **answers: object,
) -> Path:
    data: dict[str, object] = {
        "service": "api",
        "iac": "none",
        "ci": ci,
        "kit_commit": _COMMIT,
        **answers,
    }
    if deployment_target is not None:
        data["deployment_target"] = deployment_target
    return renders.shared(data)


def _github_workflows(project: Path) -> dict[str, object]:
    return {
        path.stem: yaml.load(path.read_text(encoding="utf-8"), Loader=yaml.BaseLoader)
        for path in (project / ".github/workflows").glob("*.yml")
    }


def _ado_pipelines(project: Path) -> dict[str, object]:
    return {
        path.stem: yaml.safe_load(path.read_text(encoding="utf-8"))
        for path in (project / ".azuredevops/pipelines").glob("*.yml")
    }


@pytest.mark.parametrize("ci", ["github", "azure-devops"])
def test_default_api_does_not_generate_existing_container_app_deployment(
    renders: Renders, ci: str
) -> None:
    project = _render(renders, ci=ci)
    answers = yaml.safe_load(
        (project / ".copier-answers.yml").read_text(encoding="utf-8")
    )
    assert answers.get("deployment_target", "none") == "none", (
        "The existing-container-app deployment target must default to none"
    )
    assert not (project / "infra").exists(), "Default API output must have no IaC"
    if ci == "github":
        workflows = _github_workflows(project)
        assert "ci" in workflows
        assert "image" in workflows
        assert "deploy" not in workflows, (
            "The default GitHub API render must not add a deployment workflow"
        )
    else:
        pipelines = _ado_pipelines(project)
        assert set(pipelines) == {"ci"}, (
            "The default Azure DevOps API render must not add delivery pipelines"
        )


def _assert_existing_app_only(project: Path, delivery_text: str) -> None:
    assert not (project / "infra").exists(), (
        "Existing Container App deployment must not generate infrastructure"
    )
    lowered = delivery_text.lower()
    forbidden_provisioning = (
        "az containerapp create",
        "az identity",
        "az network",
        "role assignment",
        "bicep",
        "terraform",
    )
    assert not any(term in lowered for term in forbidden_provisioning), (
        "Deployment may update an existing app only; it must not provision platform resources"
    )
    assert "sha256" in lowered, (
        "The deployment path must consume a content-addressed image digest"
    )
    assert "digest" in lowered, (
        "The deployment path must consume a content-addressed image digest"
    )
    assert ":latest" not in lowered, "Deployment must not select a mutable latest tag"
    assert "preflight" in lowered or "validate" in lowered, (
        "Deployment must run a required configuration preflight"
    )


def test_existing_container_app_github_delivery_uses_protected_environment_and_digest(
    renders: Renders,
) -> None:
    project = _render(
        renders,
        ci="github",
        deployment_target="existing-container-app",
        registry="acr",
    )
    workflows = _github_workflows(project)
    assert set(workflows) == {"ci", "image", "deploy", "dependabot-auto-merge"}, (
        "GitHub opt-in must render build and deployment paths alongside CI"
    )
    assert not (project / ".azuredevops").exists(), (
        "GitHub selection must not render Azure DevOps pipelines"
    )
    image = str(workflows["image"])
    deploy = str(workflows["deploy"])
    delivery = image + "\n" + deploy
    assert re.search(rf"agent-kit/.+@{_COMMIT}\b", delivery), (
        "Shared delivery references must pin the reviewed toolkit commit"
    )
    assert "acr" in image.lower(), (
        "Image publishing must authenticate to the existing ACR with a pinned action"
    )
    assert "azure/login@" in image, (
        "Image publishing must authenticate to the existing ACR with a pinned action"
    )
    assert "AZURE_IMAGE_CLIENT_ID" in image, (
        "Image publishing and app updates must use separately scoped identities"
    )
    assert "AZURE_DEPLOY_CLIENT_ID" in image, (
        "Image publishing and app updates must use separately scoped identities"
    )
    assert "deployment-client-id" in image, (
        "Only the deployment identity should be passed to the app-update workflow"
    )
    assert "client-id" in deploy, (
        "Only the deployment identity should be passed to the app-update workflow"
    )
    assert "environment" in deploy.lower(), (
        "GitHub deployment configuration must be scoped to a protected environment"
    )
    # Environment vars resolve only in a job bound to that environment: image.yml.
    assert "vars.AZURE_CONTAINER_APP" in image, (
        "GitHub target settings must come from environment-scoped variables"
    )
    assert "secrets." not in delivery, (
        "GitHub target settings must come from environment-scoped variables"
    )
    assert "sha256" in image.lower(), (
        "The image path must validate or produce a sha256 image digest"
    )
    assert "digest" in image.lower(), (
        "The image path must validate or produce a sha256 image digest"
    )
    assert "delivery-existing-container-app.yml@" in deploy, (
        "The deploy path must delegate the image update to the shared workflow"
    )
    assert "needs.image.outputs.image" in deploy, (
        "The deploy path must pass the published digest image to the update"
    )
    _assert_existing_app_only(project, delivery)


def test_existing_container_app_azure_devops_delivery_uses_variable_group_and_digest(
    renders: Renders,
) -> None:
    project = _render(
        renders,
        ci="azure-devops",
        deployment_target="existing-container-app",
        registry="acr",
    )
    pipelines = _ado_pipelines(project)
    assert set(pipelines) == {"ci", "image", "deploy"}, (
        "Azure DevOps opt-in must render build and deployment paths alongside CI"
    )
    assert not (project / ".github").exists(), (
        "Azure DevOps selection must not render GitHub workflows"
    )
    image = str(pipelines["image"])
    deploy = str(pipelines["deploy"])
    delivery = image + "\n" + deploy
    assert _COMMIT in delivery, (
        "Azure DevOps delivery-template references must pin the reviewed toolkit commit"
    )
    assert "acr" in image.lower(), (
        "Image publishing must authenticate to the existing ACR"
    )
    assert "AzureCLI@2" in image, (
        "Image publishing must authenticate to the existing ACR"
    )
    assert "azure-image-" in image, (
        "Image publishing and app updates must use separate service connections"
    )
    assert "azure-deploy-" in deploy, (
        "Image publishing and app updates must use separate service connections"
    )
    pipeline = pipelines["deploy"]
    assert isinstance(pipeline, dict), "The deploy pipeline must be a YAML mapping"
    deploy_parameters = pipeline["extends"]["parameters"]
    assert deploy_parameters["serviceConnection"] == "azure-deploy-{environment}", (
        "The deploy connection must come from the per-environment naming pattern"
    )
    assert "group" in deploy.lower(), (
        "ADO target settings must be supplied by a variable group and service connection"
    )
    assert "serviceconnection" in deploy.lower(), (
        "ADO target settings must be supplied by a variable group and service connection"
    )
    assert "sha256" in image.lower(), (
        "The image pipeline must produce and validate a sha256 digest"
    )
    assert "digest" in image.lower(), (
        "The image pipeline must produce and validate a sha256 digest"
    )
    assert "containerapp" in deploy.lower(), (
        "The deploy pipeline must update the existing Container App image"
    )
    assert "image" in deploy.lower(), (
        "The deploy pipeline must update the existing Container App image"
    )
    _assert_existing_app_only(project, delivery)


@pytest.mark.parametrize(
    ("answers", "message"),
    [
        (
            {"deployment_target": "new-container-app"},
            "Invalid choice",
        ),
        (
            {"deployment_target": "existing-container-app", "iac": "bicep"},
            "existing-container-app requires iac=none",
        ),
        (
            {
                "deployment_target": "existing-container-app",
                "iac": "terraform",
            },
            "existing-container-app requires iac=none",
        ),
        (
            {
                "deployment_target": "existing-container-app",
                "registry": "ghcr",
            },
            "existing-container-app requires registry=acr",
        ),
    ],
)
def test_existing_container_app_rejects_invalid_target_combinations(
    renders: Renders, answers: dict[str, str], message: str
) -> None:
    with pytest.raises(ValueError, match=message):
        _render(renders, ci="github", **answers)


def test_existing_container_app_rejects_non_api_projects(renders: Renders) -> None:
    with pytest.raises(ValueError, match="existing-container-app requires service=api"):
        renders.shared(
            {
                "kind": "frontend",
                "service": "none",
                "web": "react",
                "deployment_target": "existing-container-app",
                "kit_commit": _COMMIT,
            }
        )


@pytest.mark.parametrize(
    ("defaults", "answers", "message"),
    [
        (
            {"deployment_target": "existing-container-app"},
            {"iac": "bicep"},
            "existing-container-app requires iac=none",
        ),
        (
            {"deployment_target": "existing-container-app"},
            {"kind": "frontend", "service": "none", "web": "react"},
            "existing-container-app requires service=api",
        ),
        ({"cache": "redis"}, {"iac": "bicep"}, "Azure Redis Entra"),
    ],
)
def test_hidden_answers_from_user_settings_are_still_validated(
    renders: Renders,
    defaults: dict[str, str],
    answers: dict[str, str],
    message: str,
) -> None:
    """Copier skips validators of hidden questions, so kit_commit re-checks them."""
    data = {"service": "api", "kit_commit": _COMMIT, **answers}
    with pytest.raises(ValueError, match=message):
        renders.shared(data, settings=Settings(defaults=defaults))


def test_computed_deploys_answer_cannot_be_overridden(renders: Renders) -> None:
    with pytest.raises(ValueError, match="deploys is computed"):
        _render(renders, ci="github", deploys=True)
