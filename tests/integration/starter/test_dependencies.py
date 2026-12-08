"""Every generated project gets unattended dependency updates gated by its own CI."""

from collections.abc import Mapping
import json
from pathlib import Path
import re

from copier import run_copy
import pytest
from tests.integration.starter.rendering import Renders
import yaml

_COMMIT = "1234567890abcdef1234567890abcdef12345678"  # pragma: allowlist secret - synthetic commit SHA
_GITHUB_ACTIONS_APP = 15368  # GitHub Actions integration ID in ruleset checks
_SHA_PINNED = re.compile(r"^[\w.-]+/[\w./-]+@[0-9a-f]{40}$")
_RELEASE_DAYS = 14
_RELEASE_AGE = f"{_RELEASE_DAYS} days"
# The pipeline passes its job token by variable reference, never a literal secret.
_JOB_TOKEN = "$(System.AccessToken)"  # noqa: S105 - Azure Pipelines variable reference
_NO_SCAFFOLD = {
    "library": {"kind": "library"},
    "backend-no-service": {"kind": "backend", "service": "none"},
}
_GITHUB = {
    **_NO_SCAFFOLD,
    "api": {"kind": "backend", "service": "api", "kit_commit": _COMMIT},
    "api-bicep": {
        "kind": "backend",
        "service": "api",
        "iac": "bicep",
        "kit_commit": _COMMIT,
    },
    "web": {"kind": "frontend", "web": "react", "kit_commit": _COMMIT},
}
_AZURE = {
    "kind": "backend",
    "service": "api",
    "ci": "azure-devops",
    "iac": "none",
    "kit_commit": _COMMIT,
}


def _text(root: Path, relative: str) -> str:
    return (root / relative).read_text(encoding="utf-8")


def _required_checks(project: Path) -> tuple[list[str], list[str]]:
    """Return the checks the auto-merge job demands and those the ruleset requires."""
    workflow = yaml.safe_load(
        _text(project, ".github/workflows/dependabot-auto-merge.yml")
    )
    demanded = workflow["jobs"]["enable"]["steps"][0]["env"]["REQUIRED_CHECKS"]
    ruleset = json.loads(_text(project, ".github/rulesets/main.json"))
    (rule,) = [r for r in ruleset["rules"] if r["type"] == "required_status_checks"]
    checks = rule["parameters"]["required_status_checks"]
    assert {check["integration_id"] for check in checks} == {_GITHUB_ACTIONS_APP}
    return demanded.split("\n")[:-1], [check["context"] for check in checks]


@pytest.mark.parametrize("answers", _NO_SCAFFOLD.values(), ids=_NO_SCAFFOLD)
def test_github_project_without_scaffold_gets_dependabot_and_its_own_ci(
    renders: Renders, answers: Mapping[str, object]
) -> None:
    project = renders.shared(answers)
    config = yaml.safe_load(_text(project, ".github/dependabot.yml"))
    updates = {item["package-ecosystem"]: item for item in config["updates"]}
    assert set(updates) == {"github-actions", "uv"}
    assert (project / "pyproject.toml").is_file()
    assert "ignore" not in updates["github-actions"]
    for item in updates.values():
        assert item["cooldown"]["default-days"] == _RELEASE_DAYS

    workflow = yaml.safe_load(_text(project, ".github/workflows/ci.yml"))
    assert workflow["permissions"] == {}
    assert "pull_request" in workflow[True]
    (job,) = workflow["jobs"].values()
    assert job["name"] == "Check"
    assert job["permissions"] == {"contents": "read"}
    uses = [step["uses"] for step in job["steps"] if "uses" in step]
    assert uses
    assert all(_SHA_PINNED.match(use) for use in uses)
    commands = "\n".join(step.get("run", "") for step in job["steps"])
    assert "uv sync --locked" in commands
    assert "apm install --frozen --target copilot" in commands
    assert "apm audit --ci --policy ./apm-policy.yml" in commands
    assert "lfr-ai/agent-kit" not in _text(project, ".github/workflows/ci.yml")

    demanded, required = _required_checks(project)
    assert demanded == required == ["Check"]
    readme = _text(project, "README.md")
    assert "Allow auto-merge" in readme
    assert ".github/rulesets/main.json" in readme


@pytest.mark.parametrize("answers", _GITHUB.values(), ids=_GITHUB)
def test_github_auto_merge_waits_for_every_ci_gate(
    renders: Renders, answers: Mapping[str, object]
) -> None:
    project = renders.shared(answers)
    demanded, required = _required_checks(project)
    assert demanded == required
    workflow = yaml.safe_load(_text(project, ".github/workflows/ci.yml"))
    job_names = {job.get("name") for job in workflow["jobs"].values()}
    # A reusable workflow's check is named "<caller job> / <called job>".
    assert {check.split(" / ")[0] for check in required} <= job_names

    automerge = yaml.safe_load(
        _text(project, ".github/workflows/dependabot-auto-merge.yml")
    )
    assert automerge["permissions"] == {}
    assert automerge[True] == "pull_request"
    job = automerge["jobs"]["enable"]
    assert "dependabot[bot]" in job["if"]
    assert "dependabot/docker" not in job["if"]
    # The API image workflow uses actions no pull request check runs.
    actions_merge = "dependabot/github_actions/" in job["if"]
    assert actions_merge is (answers.get("service") != "api")
    guard, merge = job["steps"]
    assert "rules/branches/$BASE_REF" in guard["run"]
    assert "--auto --squash --match-head-commit" in merge["run"]
    readme = _text(project, "README.md")
    assert readme.count("## Dependency updates") == 1
    for check in required:
        assert f"`{check}`" in readme


def test_azure_devops_without_renovate_renders_no_dependency_bot(
    renders: Renders,
) -> None:
    project = renders.shared(_AZURE)
    assert not (project / ".github").exists()
    assert not (project / "renovate.json").exists()
    assert not (project / ".azuredevops/pipelines/renovate.yml").exists()
    assert "renovate=true" in _text(project, "README.md")


@pytest.mark.parametrize("deploys", [False, True], ids=["ci-only", "bicep"])
def test_azure_devops_renovate_auto_completes_tested_updates(
    renders: Renders, *, deploys: bool
) -> None:
    answers = {**_AZURE, "renovate": True}
    if deploys:
        answers |= {"iac": "bicep", "registry": "acr"}
    project = renders.shared(answers)
    assert not (project / ".github").exists()
    config = json.loads(_text(project, "renovate.json"))
    assert config["automerge"] is config["platformAutomerge"] is True
    assert config["lockFileMaintenance"]["automerge"] is False
    assert config["lockFileMaintenance"]["enabled"] is True
    assert config["minimumReleaseAge"] == _RELEASE_AGE
    assert config["osvVulnerabilityAlerts"] is True
    assert config["vulnerabilityAlerts"]["minimumReleaseAge"] is None
    assert config["semanticCommitType"] == "build"
    assert ":semanticCommits" in config["extends"]
    assert config.get("azure-pipelines", {}).get("enabled", False) is deploys
    rules = config["packageRules"]
    held = {
        manager
        for rule in rules
        if rule.get("automerge") is False
        for manager in rule["matchManagers"]
    }
    assert {"dockerfile", "docker-compose", "azure-pipelines", "custom.regex"} <= held
    disabled = {
        name
        for rule in rules
        if rule.get("enabled") is False
        for name in rule.get("matchPackageNames", [])
    }
    assert {"uv-build", "platform-kit-runtime"} <= disabled

    pipeline_text = _text(project, ".azuredevops/pipelines/renovate.yml")
    pipeline = yaml.safe_load(pipeline_text)
    assert pipeline["trigger"] == pipeline["pr"] == "none"
    assert pipeline["schedules"]
    assert pipeline["steps"][1]["env"]["RENOVATE_TOKEN"] == _JOB_TOKEN
    (manager,) = config["customManagers"]
    (pattern,) = manager["matchStrings"]
    image = re.search(pattern.replace("(?<", "(?P<"), pipeline_text)
    assert image is not None
    assert image["currentDigest"].startswith("sha256:")
    readme = _text(project, "README.md")
    assert readme.count("## Dependency updates") == 1
    assert "Contribute to pull requests" in readme
    assert "build validation" in readme


def test_renovate_requires_azure_devops(template_source: Path, tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="renovate requires ci=azure-devops"):
        run_copy(
            str(template_source),
            tmp_path / "app",
            data={"kind": "library", "renovate": True},
            defaults=True,
            quiet=True,
        )
    assert not (tmp_path / "app/renovate.json").exists()
