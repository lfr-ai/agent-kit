"""Every generated project gets dependency updates gated by its own CI; majors wait for review."""

from collections.abc import Mapping
import json
import os
from pathlib import Path
import re
import subprocess

from copier import run_copy
import pytest
from tests.integration.starter.rendering import Renders, installed_bash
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
    # Every ecosystem auto-merges non-major updates; the required checks gate them.
    assert "startsWith(github.head_ref" not in job["if"]
    guard, update, merge = job["steps"]
    assert "rules/branches/$BASE_REF" in guard["run"]
    assert "version-update:semver-major" in update["run"]
    assert merge["if"] == "steps.update.outputs.major != 'true'"
    assert "--auto --squash --match-head-commit" in merge["run"]
    readme = _text(project, "README.md")
    assert readme.count("## Dependency updates") == 1
    for check in required:
        assert f"`{check}`" in readme


def _dependabot_message(update_type: str | None) -> str:
    lines = ["build(deps): bump x", "", "---", "updated-dependencies:"]
    lines.append("- dependency-name: x")
    if update_type:
        lines.append(f"  update-type: {update_type}")
    return "\n".join(lines)


_MAJOR = _dependabot_message("version-update:semver-major")


@pytest.mark.parametrize(
    ("messages", "major"),
    [
        ([_MAJOR], True),
        ([_dependabot_message("version-update:semver-minor")], False),
        # Pre-commit revisions and digests carry no update-type.
        ([_dependabot_message(None)], False),
        # A later merge commit at the head must not hide the major.
        ([_MAJOR, "Merge branch 'main' into dependabot/uv/x"], True),
    ],
    ids=["major", "minor", "unclassified", "major-under-merge-commit"],
)
def test_github_auto_merge_leaves_major_updates_for_review(
    renders: Renders, tmp_path: Path, messages: list[str], *, major: bool
) -> None:
    project = renders.shared(_NO_SCAFFOLD["library"])
    workflow = yaml.safe_load(
        _text(project, ".github/workflows/dependabot-auto-merge.yml")
    )
    steps = workflow["jobs"]["enable"]["steps"]
    (step,) = [s for s in steps if s.get("id") == "update"]
    output = tmp_path / "output"
    output.touch()
    calls = tmp_path / "calls"
    calls.touch()
    # A shell function stands in for gh: it lists the PR's commit messages and
    # records every other invocation.
    script = (
        'gh() { if [ "$1" = api ]; then printf "%s\\n" "$MESSAGES"; '
        'else echo "$*" >> "$CALLS"; fi; }\n' + step["run"]
    )
    result = subprocess.run(  # noqa: S603 - installed Bash runs the rendered step with gh stubbed
        [installed_bash(), "-c", script],
        env={
            **os.environ,
            "MESSAGES": "\n".join(messages),
            "CALLS": calls.as_posix(),
            "GITHUB_OUTPUT": output.as_posix(),
            "GITHUB_REPOSITORY": "example/app",
            "PR_NUMBER": "7",
            "PR_URL": "https://github.com/example/app/pull/7",
        },
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
    )
    assert result.returncode == 0, result.stderr
    assert (output.read_text(encoding="utf-8").strip() == "major=true") is major
    assert ("Major update" in result.stdout) is major
    # A merge queued for an earlier, non-major revision is cancelled.
    expected = ["pr merge https://github.com/example/app/pull/7 --disable-auto"]
    assert calls.read_text(encoding="utf-8").splitlines() == (expected if major else [])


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
    assert "automerge" not in config["lockFileMaintenance"]  # inherits automerge
    assert config["lockFileMaintenance"]["enabled"] is True
    assert config["minimumReleaseAge"] == _RELEASE_AGE
    assert config["osvVulnerabilityAlerts"] is True
    assert config["vulnerabilityAlerts"]["minimumReleaseAge"] is None
    assert config["semanticCommitType"] == "build"
    assert ":semanticCommits" in config["extends"]
    assert config.get("azure-pipelines", {}).get("enabled", False) is deploys
    rules = config["packageRules"]
    held = [rule for rule in rules if rule.get("automerge", True) is not True]
    assert held == [
        {
            "description": held[0]["description"],
            "matchUpdateTypes": ["major"],
            "automerge": False,
        }
    ]
    assert not any(rule.get("automerge") is True for rule in rules)  # none re-enable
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
