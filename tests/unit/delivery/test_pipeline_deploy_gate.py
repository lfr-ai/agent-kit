"""Azure DevOps deploy-branch gate, preview artifact guidance and check caching."""

from __future__ import annotations

from typing import TYPE_CHECKING, Final

import pytest

from delivery_tools.catalog import ROOT
from delivery_tools.documents import mapping, read_catalog_yaml, read_yaml

if TYPE_CHECKING:
    from pathlib import Path

WORKFLOWS: Final[Path] = ROOT.parents[1] / ".github/workflows"
EXTENDS: Final[Path] = ROOT / "azure-devops/extends/azure-deploy.yml"
STEPS: Final[Path] = ROOT / "azure-devops/steps/azure-deploy.yml"
ADO_CHECK: Final[Path] = ROOT / "azure-devops/steps/terraform-check.yml"
GITHUB_CHECK: Final[Path] = WORKFLOWS / "delivery-terraform-check.yml"
GITHUB_DEPLOY: Final[Path] = WORKFLOWS / "delivery-azure-deploy.yml"


def _parameters(path: Path) -> dict[str, dict[str, object]]:
    items = read_yaml(path)["parameters"]
    assert isinstance(items, list)
    return {str(mapping(item)["name"]): mapping(item) for item in items}


def _text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _deploy_stage() -> dict[str, object]:
    return _stage("deploy_")


def _stage(prefix: str) -> dict[str, object]:
    (each,) = mapping(_stage_list()[-1]).values()
    assert isinstance(each, list)
    (stage,) = (
        mapping(item) for item in each if str(mapping(item)["stage"]).startswith(prefix)
    )
    return stage


def _stage_list() -> list[object]:
    stages = read_yaml(EXTENDS)["stages"]
    assert isinstance(stages, list)
    return stages


def test_deploy_branch_defaults_to_main() -> None:
    assert _parameters(EXTENDS)["deployBranch"]["default"] == "refs/heads/main"
    assert _parameters(STEPS)["deployBranch"]["default"] == ""


def test_connection_pattern_without_environment_fails_the_first_stage() -> None:
    guard, each = _stage_list()
    ((condition, stages),) = mapping(guard).items()
    assert condition == (
        "${{ if not(contains(parameters.serviceConnection, '{environment}')) }}"
    )
    assert isinstance(stages, list)
    (stage,) = stages
    assert mapping(stage)["stage"] == "invalid_service_connection"
    assert "exit 1" in str(stage)
    assert "${{ each environment in parameters.environments }}" in mapping(each)


def test_deploy_stage_requires_branch_and_rejects_pull_requests() -> None:
    condition = " ".join(str(_deploy_stage()["condition"]).split())
    assert condition.startswith("and(succeeded(),")
    assert (
        "eq(variables['Build.SourceBranch'], '${{ parameters.deployBranch }}')"
        in condition
    )
    assert "ne(variables['Build.Reason'], 'PullRequest')" in condition


def test_preview_stage_has_the_deploy_branch_gate() -> None:
    """A what-if or plan runs consumer code with the deploy identity, so gate it too."""
    preview = _stage("preview_")
    assert "condition" in preview
    assert preview["condition"] == _deploy_stage()["condition"]


def _deployment_job(prefix: str) -> dict[str, object]:
    jobs = _stage(prefix)["jobs"]
    assert isinstance(jobs, list)
    assert len(jobs) == 1, "No unapproved sibling job may acquire Azure tokens"
    job = mapping(jobs[0])
    assert "deployment" in job, "Azure-token jobs must consume environment checks"
    assert "job" not in job
    assert "steps" not in job, "Steps must execute inside the deployment strategy"
    return job


def _deployment_steps(prefix: str) -> list[object]:
    strategy = mapping(_deployment_job(prefix)["strategy"])
    assert set(strategy) == {"runOnce"}
    run_once = mapping(strategy["runOnce"])
    assert set(run_once) == {"deploy"}, "No alternate hook may acquire preview tokens"
    steps = mapping(run_once["deploy"])["steps"]
    assert isinstance(steps, list)
    return steps


def test_preview_deployment_requires_the_same_environment_approval_as_deploy() -> None:
    preview = _deployment_job("preview_")
    deploy = _deployment_job("deploy_")
    assert preview["deployment"] == "preview"
    assert preview["environment"] == deploy["environment"] == "${{ environment.name }}"
    assert preview["timeoutInMinutes"] == "${{ parameters.timeoutMinutes }}"
    assert preview["workspace"] == {"clean": "all"}
    assert _deployment_steps("preview_")


def test_preview_deployment_keeps_guarded_template_and_saved_plan_wiring() -> None:
    steps = _deployment_steps("preview_")
    assert len(steps) == 2, "Checkout and the trusted template belong behind approval"
    assert mapping(steps[0]) == {"checkout": "self", "persistCredentials": False}
    template = mapping(steps[1])
    assert template["template"] == "../steps/azure-deploy.yml"
    parameters = mapping(template["parameters"])
    assert parameters["mode"] == "preview"
    for name in (
        "environment",
        "parametersFile",
        "resourceGroup",
        "tfstateStorageAccount",
    ):
        field = "name" if name == "environment" else name
        assert parameters[name] == f"${{{{ environment.{field} }}}}"
    assert parameters["serviceConnection"] == (
        "${{ coalesce(environment.serviceConnection, "
        "replace(parameters.serviceConnection, '{environment}', environment.name)) }}"
    )
    for name in (
        "iac",
        "workingDirectory",
        "image",
        "tfstateContainer",
        "bicepVersion",
        "terraformVersion",
        "terraformSha256",
        "deployBranch",
    ):
        assert parameters[name] == f"${{{{ parameters.{name} }}}}"


def test_preview_publication_and_deploy_download_share_saved_plan_artifact() -> None:
    steps = read_yaml(STEPS)["steps"]
    assert isinstance(steps, list)
    branches = {
        key: value
        for step in steps
        for key, value in mapping(step).items()
        if key.startswith("${{")
    }
    publish = branches["${{ if eq(parameters.mode, 'preview') }}"]
    download = branches["${{ if eq(parameters.mode, 'deploy') }}"]
    assert isinstance(publish, list)
    assert isinstance(download, list)
    (publication,) = map(mapping, publish)
    (consumption,) = map(mapping, download)
    artifact = "delivery-azure-deploy-${{ parameters.environment }}"
    assert publication["publish"] == f"$(Pipeline.Workspace)/{artifact}"
    assert publication["artifact"] == consumption["artifact"] == artifact
    assert consumption["download"] == "current"
    # Without a download step, the preview deployment job fetches every run artifact.
    first_keys = [next(iter(mapping(step))) for step in steps]
    deploy = first_keys.index("${{ if eq(parameters.mode, 'deploy') }}")
    assert steps[deploy + 1] == {"${{ else }}": [{"download": "none"}]}
    terraform = branches["${{ if eq(parameters.iac, 'terraform') }}"]
    assert isinstance(terraform, list)
    (azure_cli,) = (
        mapping(step) for step in terraform if mapping(step).get("task") == "AzureCLI@2"
    )
    assert mapping(azure_cli["env"])["ARTIFACT"] == f"$(Pipeline.Workspace)/{artifact}"
    script = str(mapping(azure_cli["inputs"])["inlineScript"])
    assert '"-out=${ARTIFACT}/tfplan"' in script
    assert 'terraform apply -input=false "${ARTIFACT}/tfplan"' in script


def test_github_preview_remains_bound_to_the_deploy_environment() -> None:
    jobs = mapping(read_catalog_yaml(GITHUB_DEPLOY)["jobs"])
    preview = mapping(jobs["plan"])
    deploy = mapping(jobs["deploy"])
    assert mapping(preview["environment"])["name"] == "${{ inputs.environment }}"
    assert mapping(preview["environment"])["name"] == deploy["environment"]
    assert mapping(preview["environment"])["deployment"] is False
    assert mapping(preview["permissions"])["id-token"] == "write"


@pytest.mark.parametrize("prefix", ["preview_", "deploy_"])
def test_stages_select_hosted_or_named_pool(prefix: str) -> None:
    assert _parameters(EXTENDS)["pool"]["default"] == "hosted"
    assert _parameters(EXTENDS)["vmImage"]["default"] == "ubuntu-24.04"
    assert _stage(prefix)["pool"] == {
        "${{ if eq(parameters.pool, 'hosted') }}": {
            "vmImage": "${{ parameters.vmImage }}"
        },
        "${{ else }}": {"name": "${{ parameters.pool }}"},
    }


def test_both_stages_pass_branch_to_step_guard() -> None:
    text = _text(EXTENDS)
    assert text.count("deployBranch: ${{ parameters.deployBranch }}") == 2
    steps = _text(STEPS)
    assert "DEPLOY_BRANCH: ${{ parameters.deployBranch }}" in steps
    assert 'fail "Pull-request builds must not preview or deploy"' in steps
    assert 'fail "Only ${DEPLOY_BRANCH} may preview or deploy"' in steps
    assert '[[ "${BUILD_SOURCEBRANCH:-}" == "$DEPLOY_BRANCH" ]] ||' in steps
    assert '"${MODE:-}" == deploy' not in steps


def test_environment_checks_stay_documented_as_defense_in_depth() -> None:
    header = _text(EXTENDS).split("parameters:", 1)[0]
    for check in ("Branch control", "Approvals", "Exclusive lock", "Required template"):
        assert check in header
    for text in ("Preview and deploy stages", "bicep-check.yml", "terraform-check.yml"):
        assert text in header


def test_deploy_guide_documents_gated_preview_and_connection_checks() -> None:
    guide = " ".join(_text(ROOT / "docs/deploy.md").split())
    assert "Each `preview_<name>` and `deploy_<name>` stage runs only when" in guide
    assert (
        "On every deploy service connection (`azure-deploy-<env>` by default), add *Branch control*"
        in guide
    )
    assert (
        "Give every image service connection (`azure-image-<env>` by default) the same *Branch control*"
        in guide
    )
    assert "`azure-<env>`" not in guide
    assert "On the prod service connection" not in guide


def test_preview_artifact_documents_retention_and_secret_handling() -> None:
    publish = _text(STEPS).split("Preview artifact retention and secrets", 1)[1]
    assert "retention" in publish
    assert "Key Vault" in publish
    assert "sensitive" in publish


def test_terraform_checks_cache_providers() -> None:
    ado = _text(ADO_CHECK)
    assert "task: Cache@2" in ado
    assert ".terraform.lock.hcl" in ado
    assert "variable=TF_PLUGIN_CACHE_DIR" in ado
    github = _text(GITHUB_CHECK)
    assert "actions/cache@55cc8345863c7cc4c66a329aec7e433d2d1c52a9 # v6.1.0" in github
    assert "TF_PLUGIN_CACHE_DIR=" in github
    for path in (ADO_CHECK, GITHUB_CHECK):
        assert "terraform init -backend=false -input=false -lockfile=readonly" in _text(
            path
        )


@pytest.mark.parametrize("path", [STEPS, EXTENDS, GITHUB_DEPLOY])
def test_privileged_deploy_paths_restore_no_cache(path: Path) -> None:
    text = _text(path)
    assert "Cache@2" not in text
    assert "actions/cache@" not in text
