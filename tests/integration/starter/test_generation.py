"""Exercise Copier's APM onboarding foundation without installing capabilities."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import tomllib

from apm_cli.policy.parser import load_policy
from apm_cli.policy.policy_checks import run_policy_checks
from copier import Settings
import pytest
from tests.integration.starter.rendering import Renders
import yaml

from agent_kit.infrastructure.apm import APM_VERSION

_ROOT = Path(__file__).resolve().parents[3]
_TASK_TIMEOUT_SECONDS = 180


@pytest.mark.parametrize(
    ("kind", "ai", "identity", "iac", "profile"),
    [
        ("library", False, False, "none", "starter-library"),
        ("backend", False, False, "none", "starter-backend"),
        ("frontend", False, True, "bicep", "starter-frontend-identity-bicep"),
        (
            "fullstack",
            True,
            True,
            "terraform",
            "starter-fullstack-ai-identity-terraform",
        ),
    ],
)
def test_starter_declares_one_profile_without_copying_capabilities(
    renders: Renders,
    kind: str,
    ai: bool,
    identity: bool,
    iac: str,
    profile: str,
) -> None:
    destination = renders.shared(
        {
            "project_name": "example-app",
            "kind": kind,
            "ai": ai,
            "identity": identity,
            "iac": iac,
            "agent_provider": ["copilot", "claude"],
        }
    )
    manifest = yaml.safe_load((destination / "apm.yml").read_text(encoding="utf-8"))
    assert manifest["license"] == "LicenseRef-Proprietary"
    assert manifest["dependencies"]["apm"] == [
        f"lfr-ai/agent-kit/profiles/starters/{profile.removeprefix('starter-')}#v0.1.0"
    ]
    selected = manifest["dependencies"]["apm"][0].partition("#")[0]
    profile_path = selected.removeprefix("lfr-ai/agent-kit/")
    profile_manifest = yaml.safe_load(
        (_ROOT / profile_path / "apm.yml").read_text(encoding="utf-8")
    )
    expected_dependencies = {
        selected,
        *(
            dependency.partition("#")[0]
            if isinstance(dependency, str)
            else f"lfr-ai/agent-kit/{dependency['path']}"
            for dependency in profile_manifest["dependencies"]["apm"]
        ),
    }
    policy = yaml.safe_load(
        (destination / "apm-policy.yml").read_text(encoding="utf-8")
    )
    assert set(policy["dependencies"]["allow"]) == expected_dependencies
    assert set(policy["mcp"]["allow"]) == {
        server["name"] for server in profile_manifest["dependencies"]["mcp"]
    }
    assert manifest["targets"] == ["copilot", "claude"]
    assert not (destination / "apm.lock.yaml").exists()
    assert not (destination / ".apm").exists()
    assert not (destination / ".agents").exists()
    assert not (destination / ".claude").exists()
    # ci=github adds only dependency automation; APM copies no capabilities there.
    assert {
        path.relative_to(destination).as_posix()
        for path in (destination / ".github").rglob("*")
        if path.is_file()
    } == {
        ".github/dependabot.yml",
        ".github/rulesets/main.json",
        ".github/workflows/ci.yml",
        ".github/workflows/dependabot-auto-merge.yml",
    }
    for scaffold in [".env.example", "src", "tests"]:
        assert not (destination / scaffold).exists()
    project = tomllib.loads(
        (destination / "pyproject.toml").read_text(encoding="utf-8")
    )
    assert project["dependency-groups"]["dev"] == [f"apm-cli=={APM_VERSION}"]
    assert "dependencies" not in project["project"]
    assert "ruff" not in project.get("tool", {})
    taskfile = (destination / "Taskfile.yml").read_text(encoding="utf-8")
    assert "apm install --frozen --target copilot,claude --no-trust-bin" in taskfile
    assert "apm compile --target copilot" in taskfile
    assert "apm compile --target claude" in taskfile
    assert "apm audit --ci --policy ./apm-policy.yml" in taskfile
    assert "--no-policy" not in taskfile
    assert "--force" not in taskfile


@pytest.mark.parametrize(
    ("dependency_type", "dependency", "check_name"),
    [
        (
            "apm",
            "lfr-ai/agent-kit/packages/terraform#v0.1.0",
            "dependency-allowlist",
        ),
        (
            "mcp",
            {
                "name": "azure",
                "registry": False,
                "transport": "http",
                "url": "https://example.invalid/mcp",
            },
            "mcp-allowlist",
        ),
    ],
)
def test_starter_policy_rejects_unselected_dependency_and_server(
    renders: Renders,
    tmp_path: Path,
    dependency_type: str,
    dependency: str | dict[str, object],
    check_name: str,
) -> None:
    destination = renders.copy({}, tmp_path / "consumer")
    policy, warnings = load_policy(destination / "apm-policy.yml")
    assert not warnings
    baseline = run_policy_checks(destination, policy, fail_fast=False)
    assert all(check.passed for check in baseline.checks), [
        (check.name, check.message, check.details)
        for check in baseline.checks
        if not check.passed
    ]
    manifest_path = destination / "apm.yml"
    manifest = yaml.safe_load(manifest_path.read_text(encoding="utf-8"))
    manifest["dependencies"][dependency_type].append(dependency)
    manifest_path.write_text(yaml.safe_dump(manifest), encoding="utf-8")

    result = run_policy_checks(destination, policy, fail_fast=False)

    checks = {check.name: check.passed for check in result.checks}
    assert not checks[check_name]


@pytest.mark.parametrize(
    "project_name",
    ["../escape", "a;echo", "a b", "CON", "com2", "lpt9", "app\n", "a" * 65, ""],
)
def test_starter_rejects_unsafe_names(renders: Renders, project_name: str) -> None:
    with pytest.raises(ValueError, match="Use a lowercase hyphenated project name"):
        renders.shared({"project_name": project_name})


@pytest.mark.parametrize(
    ("data", "message"),
    [
        ({"kind": "library", "ai": True}, "AI capabilities require"),
        ({"kind": "frontend", "ai": True}, "AI capabilities require"),
        (
            {"kind": "library", "identity": True},
            "library starter does not select identity",
        ),
        (
            {"kind": "library", "iac": "bicep"},
            "library starter does not select infrastructure",
        ),
        ({"agent_provider": []}, "Select at least one agent target"),
        ({"agent_provider": ["unknown"]}, "Invalid choice"),
    ],
)
def test_starter_rejects_unsupported_combinations(
    renders: Renders,
    data: dict[str, object],
    message: str,
) -> None:
    with pytest.raises(ValueError, match=message):
        renders.shared(data)


@pytest.mark.parametrize(
    ("kind", "defaults", "message"),
    [
        ("frontend", {"ai": True}, "AI capabilities require"),
        ("frontend", {"ai_service": "text"}, "AI capabilities require"),
        ("library", {"ai": True}, "AI capabilities require"),
        ("library", {"identity": True}, "library starter does not select identity"),
        (
            "library",
            {"auth": "entra-bearer"},
            "library starter does not select identity",
        ),
        (
            "library",
            {"iac": "terraform"},
            "library starter does not select infrastructure",
        ),
    ],
)
def test_starter_rejects_hidden_defaults_for_unsupported_profiles(
    renders: Renders, kind: str, defaults: dict[str, object], message: str
) -> None:
    with pytest.raises(ValueError, match=message):
        renders.shared({"kind": kind}, settings=Settings(defaults=defaults))


@pytest.mark.parametrize("target", ["copilot", "claude"])
def test_starter_preserves_one_selected_target(renders: Renders, target: str) -> None:
    destination = renders.shared({"agent_provider": [target]})
    manifest = yaml.safe_load((destination / "apm.yml").read_text(encoding="utf-8"))
    assert manifest["targets"] == [target]
    taskfile = yaml.safe_load(
        (destination / "Taskfile.yml").read_text(encoding="utf-8")
    )
    for task in ["setup", "ci"]:
        commands = taskfile["tasks"][task]["cmds"]
        compile_commands = [
            command
            for command in commands
            if isinstance(command, str) and "apm compile" in command
        ]
        assert compile_commands == [
            f"uv run --locked --no-sync apm compile --target {target}"
        ]


def test_starter_policy_preserves_shared_security_controls(renders: Renders) -> None:
    policy = yaml.safe_load(
        (renders.shared({}) / "apm-policy.yml").read_text(encoding="utf-8")
    )
    consumer = yaml.safe_load(
        (_ROOT / ".apm/skills/kit-apm-adopt/assets/apm-policy.yml.template").read_text(
            encoding="utf-8"
        )
    )
    assert policy.keys() == consumer.keys()
    for section in ("enforcement", "fetch_failure", "security", "manifest"):
        assert policy[section] == consumer[section]
    assert policy["mcp"].keys() == consumer["mcp"].keys()
    for key in policy["mcp"].keys() - {"allow"}:
        assert policy["mcp"][key] == consumer["mcp"][key]
    assert set(policy["mcp"]["allow"]) <= set(consumer["mcp"]["allow"])


def test_starter_has_no_generation_scripts() -> None:
    config = yaml.safe_load((_ROOT / "copier.yml").read_text(encoding="utf-8"))
    assert not config.get("_tasks")
    assert not config.get("_migrations")
    assert not config.get("_jinja_extensions")


@pytest.mark.parametrize(
    ("includes", "explicit"),
    [([], True), (None, False), ("auto", False)],
)
@pytest.mark.parametrize(
    "relative",
    [
        "packages/starter/template/apm-policy.yml.jinja",
        ".apm/skills/kit-apm-adopt/assets/apm-policy.yml.template",
    ],
)
def test_consumer_policy_requires_explicit_consent_not_local_source(
    renders: Renders,
    tmp_path: Path,
    includes: object,
    explicit: bool,
    relative: str,
) -> None:
    policy_path = (
        renders.shared({}) / "apm-policy.yml"
        if relative.endswith(".jinja")
        else _ROOT / relative
    )
    policy_text = policy_path.read_text(encoding="utf-8")
    assert "trust_transitive" not in yaml.safe_load(policy_text)["mcp"]
    policy, warnings = load_policy(policy_path)
    assert not warnings
    manifest: dict[str, object] = {
        "name": "consumer",
        "version": "0.1.0",
        "license": "LicenseRef-Proprietary",
        "dependencies": {},
        "executables": {},
    }
    if includes is not None:
        manifest["includes"] = includes
    (tmp_path / "apm.yml").write_text(yaml.safe_dump(manifest), encoding="utf-8")
    result = run_policy_checks(tmp_path, policy, fail_fast=False)
    checks = {check.name: check.passed for check in result.checks}
    assert checks["required-manifest-fields"]
    assert checks["explicit-includes"] is explicit
    assert result.passed is explicit


@pytest.mark.parametrize(
    ("dependency", "allowed"),
    [
        ("lfr-ai/agent-kit/profiles/backend#v0.1.0", True),
        ("lfr-ai/agent-kit/profiles/starters/backend#v0.1.0", True),
        ("lfr-ai/agent-kit/profiles/native/copilot#v0.1.0", True),
        ("lfr-ai/agent-kit/profiles/native/claude#v0.1.0", True),
        ("unreviewed/example/profiles/backend#v0.1.0", False),
    ],
)
def test_manual_policy_recognizes_supported_profile_paths(
    tmp_path: Path, dependency: str, allowed: bool
) -> None:
    policy, warnings = load_policy(
        _ROOT / ".apm/skills/kit-apm-adopt/assets/apm-policy.yml.template"
    )
    assert not warnings
    manifest = {
        "name": "consumer",
        "version": "0.1.0",
        "license": "LicenseRef-Proprietary",
        "includes": [],
        "dependencies": {"apm": [dependency]},
    }
    (tmp_path / "apm.yml").write_text(yaml.safe_dump(manifest), encoding="utf-8")

    result = run_policy_checks(tmp_path, policy, fail_fast=False)

    checks = {check.name: check.passed for check in result.checks}
    assert checks["dependency-allowlist"] is allowed
    assert result.passed is allowed


def test_starter_task_commands_parse_without_installing(
    renders: Renders, tmp_path: Path
) -> None:
    executable = shutil.which("task")
    if executable is None:
        pytest.skip("Task is unavailable")
    destination = renders.copy({}, tmp_path / "consumer")
    before = {
        path.relative_to(destination): path.read_bytes()
        for path in destination.rglob("*")
        if path.is_file()
    }
    # The default target launches another Task process, so pass NO_COLOR by environment.
    task_env = os.environ | {"NO_COLOR": "1"}
    listing = subprocess.run(  # noqa: S603 - resolved Task; no target means default
        [executable],
        cwd=destination,
        env=task_env,
        capture_output=True,
        text=True,
        check=False,
        timeout=_TASK_TIMEOUT_SECONDS,
    )
    assert listing.returncode == 0, listing.stderr
    assert "* verify:" in listing.stdout
    launchers = {
        task["label"]: task
        for task in json.loads(
            (destination / ".vscode/tasks.json").read_text(encoding="utf-8")
        )["tasks"]
    }
    verify = launchers["Verify"]
    assert verify["command"] == "task"
    assert launchers["PR: status"]["args"] == ["pr", "--", "status"]
    for task in ["setup", "ci", *verify["args"]]:
        result = subprocess.run(  # noqa: S603 - resolved Task; fixed dry-run arguments
            [executable, "--dry", task],
            cwd=destination,
            env=task_env,
            capture_output=True,
            text=True,
            check=False,
            timeout=_TASK_TIMEOUT_SECONDS,
        )
        assert result.returncode == 0, result.stderr
        output = result.stdout + result.stderr
        assert ("apm install" in output) is (task in {"setup", "ci"})
        assert "apm audit --ci --policy ./apm-policy.yml" in output
    status = subprocess.run(  # noqa: S603 - resolved Task; fixed dry-run arguments
        [executable, "--dry", "pr", "--", "status"],
        cwd=destination,
        env=task_env,
        capture_output=True,
        text=True,
        check=False,
        timeout=_TASK_TIMEOUT_SECONDS,
    )
    assert status.returncode == 0, status.stderr
    assert "pr_delivery.py status" in status.stdout + status.stderr
    after = {
        path.relative_to(destination): path.read_bytes()
        for path in destination.rglob("*")
        if path.is_file()
    }
    assert after == before
