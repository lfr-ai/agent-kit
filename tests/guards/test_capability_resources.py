"""Resource depth is a delivery contract, not a skill-name coverage claim."""

from contextlib import nullcontext
import importlib.metadata
import json
from pathlib import Path
import subprocess
import sys
import sysconfig
from unittest.mock import Mock

import pytest
from scripts.apm_smoke import (
    _SMOKE_SELECTIONS,
    executable_failures,
    fixture_environment,
    resource_failures,
)
from scripts.checks.markdown import local_link_targets
from scripts.checks.resources import check, inventory

from agent_kit.application.catalog import CatalogService
from agent_kit.core.models import CatalogSnapshot, SourceDocument
from agent_kit.core.text import markdown_link_targets
from agent_kit.infrastructure import apm as apm_module
from agent_kit.infrastructure.catalog import FileCatalogAdapter
from scripts import apm_native_smoke, apm_smoke, build_profiles

_ROOT = Path(__file__).resolve().parents[2]
_SELF_CHECKS = sorted(
    path
    for path in (_ROOT / "packages").glob("*/.apm/skills/*/assets/**/*.py")
    if path.name
    not in {
        "check_python.py",  # Covered by test_convention_asset.py.
        "check_backend_wiring.py",  # Explicit-input CLI regressions below.
        "check_method_ordering.py",
        "check_response_model_redundancy.py",  # test_portable_backend_cli.py.
        "compare_openapi.py",
        "check_port_adapter_binding.py",
        "verify_stream_events.py",  # Dedicated test_ai_resources.py contracts.
        "verify_queue_messages.py",
        "pr_delivery.py",  # Operator helper; test_shared_pr_delivery.py.
        "__init__.py",
    }
)


@pytest.fixture(autouse=True)
def _no_workload_lock(monkeypatch: pytest.MonkeyPatch) -> None:
    # xdist workers share one child lock, so a contended wait would print into
    # the exact stderr these tests assert. test_workload_budget covers locking.
    monkeypatch.setattr(apm_smoke, "hold_workload", nullcontext)


def _skill(root: Path) -> Path:
    path = root / "packages/example/.apm/skills/kit-example"
    path.mkdir(parents=True)
    (path / "SKILL.md").write_text(
        "---\nname: kit-example\ndescription: Use when testing.\nlicense: MIT\n---\n"
        "1. Read [guide](references/guide.md).\n",
        encoding="utf-8",
    )
    (path / "references").mkdir()
    (path / "references/guide.md").write_text(
        "# Guide\n\nUse the [worksheet](../assets/case.md.template).\n",
        encoding="utf-8",
    )
    (path / "assets").mkdir()
    (path / "assets/case.md.template").write_text(
        "# Case\n\n- Expected behavior:\n- Actual evidence:\n", encoding="utf-8"
    )
    return path


def test_transitively_linked_resources_are_deliverable(tmp_path: Path) -> None:
    _skill(tmp_path)
    assert check(tmp_path) == []
    assert inventory(tmp_path)[0]["references"] == ["references/guide.md"]
    assert inventory(tmp_path)[0]["assets"] == ["assets/case.md.template"]


def test_checklist_only_skill_fails(tmp_path: Path) -> None:
    path = _skill(tmp_path)
    (path / "references/guide.md").unlink()
    (path / "assets/case.md.template").unlink()
    failures = check(tmp_path)
    assert any("reference" in failure for failure in failures)
    assert any("asset" in failure for failure in failures)


def test_unlinked_decorative_resource_does_not_satisfy_gate(tmp_path: Path) -> None:
    path = _skill(tmp_path)
    (path / "references/guide.md").write_text("# No asset link\n", encoding="utf-8")
    assert any("reachable asset" in failure for failure in check(tmp_path))


@pytest.mark.parametrize("marker", ["```", "~~~~"])
def test_code_example_links_do_not_make_assets_discoverable(
    tmp_path: Path, marker: str
) -> None:
    path = _skill(tmp_path)
    guide = path / "references/guide.md"
    guide.write_text(
        f"# Guide\n\n{marker}markdown\n"
        "[example](../assets/case.md.template)\n"
        f"{marker}\n",
        encoding="utf-8",
    )

    assert any("reachable asset" in failure for failure in check(tmp_path))

    with guide.open("a", encoding="utf-8") as stream:
        stream.write("\nUse the [worksheet](../assets/case.md.template).\n")
    assert check(tmp_path) == []


def test_resource_links_must_stay_inside_their_skill(tmp_path: Path) -> None:
    path = _skill(tmp_path)
    sibling = path.parent / "kit-other/references"
    sibling.mkdir(parents=True)
    (sibling / "loop.md").write_text("# Loop\n", encoding="utf-8")
    with (path / "SKILL.md").open("a", encoding="utf-8") as stream:
        stream.write("2. Use the [loop](../kit-other/references/loop.md).\n")

    assert check(tmp_path) == [
        "kit-example: SKILL.md links outside the skill: ../kit-other/references/loop.md"
    ]


@pytest.mark.parametrize(
    ("document", "target"),
    [
        ("references/guide.md", "../../kit-other/references/loop.md"),
        ("references/guide.md", "/outside.md"),
    ],
)
def test_nested_and_absolute_resource_links_cannot_escape(
    tmp_path: Path, document: str, target: str
) -> None:
    path = _skill(tmp_path)
    with (path / document).open("a", encoding="utf-8") as stream:
        stream.write(f"\n[escape]({target})\n")

    assert check(tmp_path) == [
        f"kit-example: {document} links outside the skill: {target}"
    ]


def test_nonlocal_resource_links_are_not_escape_attempts(tmp_path: Path) -> None:
    path = _skill(tmp_path)
    guide = path / "references/guide.md"
    with guide.open("a", encoding="utf-8") as stream:
        stream.write(
            "\n[website](https://example.com/doc) [email](mailto:team@example.com) "
            "[anchor](#section) [query](?raw)\n"
        )

    assert check(tmp_path) == []


def test_documentation_checker_ignores_fenced_code_not_actual_links() -> None:
    text = (
        "```python\n"
        "def logged[**P, R](function: Callable[P, R]) -> Callable[P, R]: ...\n"
        "[example](missing.md)\n"
        "```\n"
        "[actual](real.md)\n"
    )

    assert list(local_link_targets(text)) == ["real.md"]


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("", []),
        ("[empty]()", []),
        ("[page](page.md)\n![image](image.svg)", ["page.md", "image.svg"]),
        ('[page](<a b.md> "title")', ["a b.md"]),
        ("```python\n[fake](missing.md)\n", []),
        ("````python\n```\n[fake](missing.md)\n````\n[real](real.md)", ["real.md"]),
        ("~~~python\n```\n[fake](missing.md)\n~~~\n[real](real.md)", ["real.md"]),
        ("```lang`invalid\n[real](real.md)", ["real.md"]),
        ("````python\n```\n[fake](missing.md)\n", []),
        ("```python\n[fake](missing.md)\n```not-a-close\n[also](missing.md)", []),
        ("~~~python\r\n[fake](missing.md)\r\n~~~~ \t\r\n[real](real.md)", ["real.md"]),
    ],
)
def test_shared_inline_link_scanner_respects_fence_boundaries(
    text: str, expected: list[str]
) -> None:
    assert list(markdown_link_targets(text)) == expected


def test_invalid_python_resource_is_rejected_without_execution(
    tmp_path: Path,
) -> None:
    path = _skill(tmp_path)
    (path / "assets/check.py").write_text("if :\n", encoding="utf-8")
    assert any("Python syntax" in failure for failure in check(tmp_path))


def test_nested_skill_template_is_not_an_authored_capability(tmp_path: Path) -> None:
    path = _skill(tmp_path)
    (path / "assets/SKILL.md.template").write_text("Example only\n", encoding="utf-8")
    assert len(inventory(tmp_path)) == 1


def test_empty_resource_tree_is_not_success(tmp_path: Path) -> None:
    assert check(tmp_path) == ["no canonical skills found"]


def test_real_delivery_check_detects_missing_and_changed_resource_bytes(
    tmp_path: Path,
) -> None:
    relative = "kit-example/assets/check.py"
    expected = {relative: b"original"}
    assert resource_failures(expected, destination=tmp_path) == [relative]
    target = tmp_path / relative
    target.parent.mkdir(parents=True)
    target.write_bytes(b"altered")
    assert resource_failures(expected, destination=tmp_path) == [relative]
    target.write_bytes(b"original")
    assert resource_failures(expected, destination=tmp_path) == []
    unexpected = target.parent / "AGENTS.md"
    unexpected.write_bytes(b"unexpected always-on context")
    assert resource_failures(expected, destination=tmp_path) == [
        "kit-example/assets/AGENTS.md"
    ]


def test_hook_delivery_compares_the_composed_copy_not_the_live_checkout(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    checkout = tmp_path / "checkout"
    source = checkout / "packages/shared/.apm/hooks/scripts"
    source.mkdir(parents=True)
    (source / "guard.policy").write_bytes(b"edited after composition")
    monkeypatch.setattr(apm_smoke, "_ROOT", checkout)
    package = tmp_path / "package"
    (package / ".github/hooks").mkdir(parents=True)
    (package / ".claude").mkdir()
    (package / "apm.yml").write_text('{"name": "kit"}', encoding="utf-8")
    (package / ".github/hooks/kit-git-guard.json").write_text(
        "git_guard.py", encoding="utf-8"
    )
    (package / ".claude/settings.json").write_text("git_guard.py", encoding="utf-8")
    composed = package / ".apm/hooks/scripts/guard.policy"
    delivered = [
        package / ".github/hooks/scripts/kit/scripts/guard.policy",
        package / ".claude/hooks/kit/scripts/guard.policy",
    ]
    for path in (composed, *delivered):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"composed")

    assert executable_failures(package, servers=set()) == []
    shared = package / ".mcp.json"
    shared.write_text('{"mcpServers":{"example":{}}}', encoding="utf-8")
    assert executable_failures(package, servers={"example"}) == []
    duplicate = package / ".github/mcp.json"
    duplicate.write_bytes(shared.read_bytes())
    assert executable_failures(package, servers={"example"}) == [
        ".github/mcp.json: delivered MCP servers differ from the manifest"
    ]
    duplicate.unlink()
    shared.unlink()
    delivered[1].write_bytes(b"altered")
    assert executable_failures(package, servers=set()) == [
        ".claude/hooks/kit/scripts: guard.policy is missing or altered"
    ]
    delivered[1].write_bytes(b"composed")
    composed.unlink()
    assert executable_failures(package, servers=set()) == [
        ".github/hooks/scripts/kit/scripts: guard.policy is missing or altered",
        ".claude/hooks/kit/scripts: guard.policy is missing or altered",
    ]


def test_apm_fixture_home_is_local_and_does_not_mutate_parent_environment(
    tmp_path: Path,
) -> None:
    parent = {"HOME": "original", "USERPROFILE": "original", "PATH": "tool-path"}
    isolated = fixture_environment(parent, home=tmp_path)
    assert isolated["HOME"] == str(tmp_path)
    assert isolated["USERPROFILE"] == str(tmp_path)
    assert isolated["APM_HOME"] == str(tmp_path / ".apm")
    assert isolated["PATH"] == "tool-path"
    assert isolated["PYTHONUNBUFFERED"] == "1"
    assert isolated["PYTHONIOENCODING"] == "utf-8"
    assert isolated["GIT_CEILING_DIRECTORIES"] == str(tmp_path.parent)
    assert parent == {
        "HOME": "original",
        "USERPROFILE": "original",
        "PATH": "tool-path",
    }


def test_smoke_fixture_does_not_inherit_an_explicit_parent_git_workspace(
    tmp_path: Path,
) -> None:
    parent = dict.fromkeys(("GIT_DIR", "GIT_WORK_TREE", "GIT_COMMON_DIR"), "outside")
    assert not parent.keys() & fixture_environment(parent, home=tmp_path).keys()


def test_apm_command_timeout_remains_an_actionable_system_exit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Timeout errors keep the bounded command context and retain their cause."""
    command = ["apm", "install", "--frozen"]
    timeout = subprocess.TimeoutExpired(command, timeout=5)

    process = Mock()
    process.wait.side_effect = timeout
    stopped = Mock()
    monkeypatch.setattr(apm_smoke.subprocess, "Popen", Mock(return_value=process))
    monkeypatch.setattr(apm_smoke, "_stop_process_tree", stopped)
    with pytest.raises(
        SystemExit, match=r"Timed out after .*s: install --frozen"
    ) as error:
        apm_smoke.run(command, cwd=tmp_path, env={})

    assert error.value.__cause__ is timeout
    stopped.assert_called_once_with(process)


@pytest.mark.parametrize("timeout", [0, -1])
def test_smoke_rejects_nonpositive_deadlines_before_starting(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, timeout: int
) -> None:
    launch = Mock()
    monkeypatch.setattr(apm_smoke.subprocess, "Popen", launch)
    with pytest.raises(apm_module.InvalidAPMTimeoutError):
        apm_smoke.run(["apm"], cwd=tmp_path, env={}, timeout_seconds=timeout)
    launch.assert_not_called()


def test_smoke_launch_does_not_capture_pipes_or_allow_interactive_input(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    process = Mock()
    process.wait.return_value = 0
    launch = Mock(return_value=process)
    monkeypatch.setattr(apm_smoke.subprocess, "Popen", launch)
    apm_smoke.run(["apm", "audit"], cwd=tmp_path, env={}, timeout_seconds=7)
    assert launch.call_args.kwargs == {
        "cwd": tmp_path,
        "env": {},
        "stdin": subprocess.DEVNULL,
        "start_new_session": sys.platform != "win32",
    }
    process.wait.assert_called_once_with(timeout=7)


def test_smoke_start_failure_names_the_command_and_retains_cause(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    failure = FileNotFoundError("missing executable")
    monkeypatch.setattr(apm_smoke.subprocess, "Popen", Mock(side_effect=failure))
    with pytest.raises(SystemExit) as error:
        apm_smoke.run(["missing", "install"], cwd=tmp_path, env={})
    assert error.value.code == 1
    assert error.value.__cause__ is failure
    assert "Could not start: install" in capsys.readouterr().err


@pytest.mark.parametrize("deadline", ["0", "-1", "nan", "inf"])
def test_smoke_cli_rejects_invalid_deadlines_before_resolving_apm(
    monkeypatch: pytest.MonkeyPatch, deadline: str
) -> None:
    resolve = Mock()
    monkeypatch.setattr(apm_smoke, "_smoke_apm_executable", resolve)
    monkeypatch.setattr(sys, "argv", ["apm-smoke", "--timeout-seconds", deadline])
    with pytest.raises(SystemExit) as error:
        apm_smoke.main()
    assert error.value.code == 2
    resolve.assert_not_called()


def test_source_smoke_bootstraps_lock_before_strict_install(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    lock = tmp_path / "apm.lock.yaml"

    def run(command: list[str], **_kwargs: object) -> None:
        if command[1] == "lock":
            assert not lock.exists()
            lock.write_bytes(b"lock")
        if command[1] == "install":
            assert lock.is_file()
            assert command == [
                "apm",
                "install",
                "--no-frozen",
                "--target",
                "copilot,claude",
                "--no-trust-bin",
                "--policy",
                "./apm-policy.yml",
            ]

    launch = Mock(side_effect=run)
    monkeypatch.setattr(apm_smoke, "run", launch)
    monkeypatch.setattr(apm_smoke, "_delivered", lambda *_args, **_kwargs: True)
    assert apm_smoke._install_and_audit(
        tmp_path,
        apm="apm",
        env={},
        expected_skills={"kit-example"},
        expected_roles=set(),
        resources={},
        session_skills=("kit-example",),
        timeout_seconds=7,
    )
    assert [call.args[0][1] for call in launch.call_args_list] == [
        "policy",
        "lock",
        "install",
        "compile",
        "compile",
        "policy",
        "audit",
    ]
    assert launch.call_args_list[1].args[0] == [
        "apm",
        "lock",
        "--target",
        "copilot,claude",
    ]
    assert all(call.kwargs["cwd"] == tmp_path for call in launch.call_args_list)
    assert all(call.kwargs["timeout_seconds"] == 7 for call in launch.call_args_list)
    assert launch.call_args.args[0] == [
        "apm",
        "audit",
        "--ci",
        "--policy",
        "./apm-policy.yml",
        "--no-fail-fast",
    ]


def _smoke_installation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, *, platform: str
) -> Path:
    """Model the approved APM launcher without depending on the source checkout."""
    environment = tmp_path / "environment"
    if platform == "win32":
        scripts = environment / "Scripts"
        site = environment / "Lib/site-packages"
        launcher = "apm.exe"
        record = "../../Scripts/apm.exe"
    else:
        scripts = environment / "bin"
        site = environment / "lib/python3.13/site-packages"
        launcher = "apm"
        record = "../../../bin/apm"
    scripts.mkdir(parents=True)
    executable = scripts / launcher
    executable.write_bytes(b"approved launcher")
    executable.chmod(0o700)
    metadata = site / f"apm_cli-{apm_module.APM_VERSION}.dist-info"
    metadata.mkdir(parents=True)
    (metadata / "METADATA").write_text(
        f"Name: apm-cli\nVersion: {apm_module.APM_VERSION}\n", encoding="utf-8"
    )
    (metadata / "RECORD").write_text(f"{record},,\n", encoding="utf-8")
    distribution = importlib.metadata.PathDistribution(metadata)
    monkeypatch.setattr(importlib.metadata, "distribution", lambda _name: distribution)
    monkeypatch.setattr(sysconfig, "get_path", lambda _name: str(scripts))
    return executable


@pytest.mark.parametrize("platform", ["win32", "linux"])
@pytest.mark.parametrize("active_available", [False, True])
def test_smoke_never_invokes_foreign_path_apm(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    platform: str,
    active_available: bool,
) -> None:
    approved = _smoke_installation(tmp_path, monkeypatch, platform=platform)
    foreign = tmp_path / "foreign"
    foreign.mkdir()
    for name in ("apm", "apm.exe", "agent-kit", "agent-kit.exe"):
        executable = foreign / name
        executable.write_bytes(b"foreign launcher")
        executable.chmod(0o700)
    monkeypatch.setenv("PATH", str(foreign))
    monkeypatch.setattr(sys, "argv", ["apm-smoke", "--session"])
    if not active_available:
        approved.unlink()
    commands: list[list[str]] = []
    profiles: list[str] = []

    def run(command: list[str], *, cwd: Path, env: dict[str, str]) -> None:
        commands.append(command)

    def smoke(
        profile: str,
        features: tuple[str, ...],
        *,
        apm: str,
        env: dict[str, str],
        session_skills: tuple[str, ...],
        timeout_seconds: int,
    ) -> int:
        assert Path(apm) == approved
        assert env["APM_NO_SCRIPTS"] == "1"
        assert env["APM_NON_INTERACTIVE"] == "1"
        assert session_skills == ("kit-python-service",)
        assert timeout_seconds == 120
        profiles.append(profile)
        return 0

    monkeypatch.setattr(apm_smoke, "run", run)
    monkeypatch.setattr(apm_smoke, "smoke_profile", smoke)
    with monkeypatch.context() as platform_patch:
        platform_patch.setattr(sys, "platform", platform)
        result = apm_smoke.main()
    captured = capsys.readouterr()
    if active_available:
        assert result == 0
        assert commands == []
        assert profiles == ["backend"]
        assert captured.out == (
            "Checking source catalog...\n"
            "Passed: source catalog validation\n"
            "Released APM smoke passed; no live agent session is certified.\n"
        )
        assert captured.err == ""
    else:
        assert result == 1
        assert commands == []
        assert profiles == []
        assert captured.out == ""
        assert captured.err == "Use the locked APM environment.\n"


def test_smoke_uses_approved_apm_resolver(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    approved = str(tmp_path / "approved-launcher")
    calls: list[str] = []

    def resolve() -> str:
        calls.append("resolve")
        return approved

    def smoke(
        _profile: str, _features: tuple[str, ...], *, apm: str, **_kwargs: object
    ) -> int:
        assert apm == approved
        calls.append("profile")
        return 0

    monkeypatch.setattr(sys, "argv", ["apm-smoke", "--session"])
    monkeypatch.setattr(apm_module, "pinned_apm_executable", resolve)
    monkeypatch.setattr(apm_smoke, "run", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(apm_smoke, "smoke_profile", smoke)

    assert apm_smoke.main() == 0
    assert calls == ["resolve", "profile"]


@pytest.mark.parametrize(
    ("issue", "diagnostic"),
    [
        (
            apm_module.APMAvailabilityIssue.MISSING_PACKAGE,
            f"APM {apm_module.APM_VERSION} is required.\n",
        ),
        (
            apm_module.APMAvailabilityIssue.VERSION_MISMATCH,
            f"APM {apm_module.APM_VERSION} is required.\n",
        ),
        (
            apm_module.APMAvailabilityIssue.MISSING_EXECUTABLE,
            "Use the locked APM environment.\n",
        ),
    ],
)
def test_smoke_apm_availability_errors_preserve_diagnostics(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    issue: apm_module.APMAvailabilityIssue,
    diagnostic: str,
) -> None:
    def unavailable() -> str:
        raise apm_module.APMAvailabilityError(issue)

    monkeypatch.setattr(sys, "argv", ["apm-smoke", "--session"])
    monkeypatch.setattr(apm_module, "pinned_apm_executable", unavailable)
    monkeypatch.setattr(
        apm_smoke, "run", lambda *_args, **_kwargs: pytest.fail("must not run")
    )

    assert apm_smoke.main() == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == diagnostic


def test_smoke_does_not_require_toolkit_launcher(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(sys, "argv", ["apm-smoke", "--session"])
    monkeypatch.setattr(apm_module, "pinned_apm_executable", lambda: "approved")
    monkeypatch.setattr(apm_smoke, "smoke_profile", lambda *_args, **_kwargs: 0)

    assert apm_smoke.main() == 0


@pytest.mark.parametrize(
    "script", _SELF_CHECKS, ids=lambda path: f"{path.parent.parent.name}/{path.name}"
)
def test_portable_checkers_retain_runnable_self_checks(script: Path) -> None:
    """Run trusted source regressions, never consumer code or external services."""
    result = subprocess.run(  # noqa: S603 - repository-owned explicit checkers
        [sys.executable, str(script), "--self-test"],
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
        cwd=script.parent,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "self" in result.stdout.casefold(), result.stdout + result.stderr


@pytest.mark.parametrize(
    ("filename", "relative", "arguments", "valid", "invalid", "diagnostic"),
    [
        (
            "check_backend_wiring.py",
            "demo/presentation/api.py",
            ("--package", "demo"),
            "from demo.application import services\n",
            "from demo.infrastructure import storage\n",
            "forbidden layer 'infrastructure'",
        ),
        (
            "check_method_ordering.py",
            "helpers.py",
            (),
            "def entry():\n    return _helper()\n\ndef _helper():\n    return 1\n",
            "def _helper():\n    return 1\n\ndef entry():\n    return _helper()\n",
            "defined before its sole caller",
        ),
    ],
)
def test_explicit_input_python_checkers_have_behavioral_cli_regressions(
    tmp_path: Path,
    filename: str,
    relative: str,
    arguments: tuple[str, ...],
    valid: str,
    invalid: str,
    diagnostic: str,
) -> None:
    """Check actual valid/invalid results without adding a self-test-only CLI flag."""
    script = _ROOT / "packages/backend/.apm/skills/kit-python-service/assets" / filename
    source = tmp_path / relative
    source.parent.mkdir(parents=True, exist_ok=True)
    for text, expected in ((valid, 0), (invalid, 1)):
        source.write_text(text, encoding="utf-8")
        result = subprocess.run(  # noqa: S603 - first-party checker, synthetic input
            [sys.executable, str(script), str(tmp_path), *arguments],
            capture_output=True,
            text=True,
            check=False,
            timeout=30,
        )
        assert result.returncode == expected, result.stdout + result.stderr
        if expected:
            assert diagnostic in result.stdout


def _declared_roles() -> set[str]:
    return {
        role["id"]
        for path in (_ROOT / "packages").glob("*/.apm/skills/*/assets/agents.json")
        for role in json.loads(path.read_text(encoding="utf-8"))["roles"]
    }


_NATIVE_ROLE_PATHS = ((".github/agents/", ".agent.md"), (".claude/agents/", ".md"))


def _resource_documents(
    snapshot: CatalogSnapshot, bundles: tuple[str, ...]
) -> list[SourceDocument]:
    return [
        document
        for bundle in snapshot.bundles
        if bundle.name in bundles
        for document in bundle.files
        if not document.is_directory
        and any(
            f"/{kind}/" in document.relative_path for kind in ("references", "assets")
        )
    ]


def test_composed_all_stack_delivery_retains_resources_and_complete_role_roster() -> (
    None
):
    """Resource depth and every declared role must reach a budgeted selection."""
    snapshot = FileCatalogAdapter().load(_ROOT)
    delivered: dict[str, set[str]] = {prefix: set() for prefix, _ in _NATIVE_ROLE_PATHS}
    for profile, features in _SMOKE_SELECTIONS:
        plan = CatalogService().compose(
            snapshot, profile, features, ("copilot", "claude"), skills=()
        )
        files = {item.relative_path: item.content for item in plan.files}
        assert json.loads(files["apm.yml"])["compilation"] == {
            "exclude": [".apm/skills", ".agents/skills", ".claude/skills"]
        }
        for document in _resource_documents(snapshot, plan.bundles):
            assert files[f".apm/{document.relative_path}"] == document.content
        for prefix, suffix in _NATIVE_ROLE_PATHS:
            delivered[prefix].update(
                path.rsplit("/", 1)[-1].removesuffix(suffix)
                for path in files
                if path.startswith(prefix)
            )
    baseline = json.loads(
        (_ROOT / ".agents/agentic-setup/coverage.json").read_text(encoding="utf-8")
    )
    roles = _declared_roles()
    assert set(baseline["agents"].values()) <= roles
    assert all(names == roles for names in delivered.values())


def test_bounded_smoke_matrix_covers_every_portable_bundle() -> None:
    """Split runtime work, never reduce the checked library to fit timeouts."""
    snapshot = FileCatalogAdapter().load(_ROOT)
    selected: set[str] = set()
    for profile, features in _SMOKE_SELECTIONS:
        plan = CatalogService().compose(snapshot, profile, features, (), skills=())
        selected.update(plan.bundles)
    assert selected == {
        bundle.name for bundle in snapshot.bundles if bundle.kind == "portable"
    }


@pytest.mark.parametrize("platform", ["win32", "linux"])
def test_smoke_ignores_foreign_path_toolkit_launcher(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    platform: str,
) -> None:
    """The smoke does not invoke a toolkit launcher from PATH."""
    _smoke_installation(tmp_path, monkeypatch, platform=platform)
    toolkit = "agent-kit.exe" if platform == "win32" else "agent-kit"
    foreign = tmp_path / "foreign"
    foreign.mkdir()
    (foreign / toolkit).write_bytes(b"foreign launcher")
    (foreign / toolkit).chmod(0o700)
    monkeypatch.setenv("PATH", str(foreign))
    monkeypatch.setattr(sys, "argv", ["apm-smoke", "--session"])
    commands: list[list[str]] = []
    monkeypatch.setattr(
        apm_smoke, "run", lambda command, **_kwargs: commands.append(command)
    )
    monkeypatch.setattr(apm_smoke, "smoke_profile", lambda *_args, **_kwargs: 0)
    with monkeypatch.context() as platform_patch:
        platform_patch.setattr(sys, "platform", platform)
        result = apm_smoke.main()

    assert result == 0
    assert commands == []
    assert capsys.readouterr().err == ""


@pytest.mark.parametrize("change", ["missing", "metadata", "unexpected-target"])
def test_native_profile_smoke_rejects_roster_and_metadata_drift(
    tmp_path: Path, change: str
) -> None:
    relative = ".github/agents/kit-debug.agent.md"
    content = b"---\nname: kit-debug\ntools: [read, search]\n---\nInspect.\n"
    target = tmp_path / relative
    target.parent.mkdir(parents=True)
    target.write_bytes(content)
    if change == "missing":
        target.unlink()
    elif change == "metadata":
        target.write_bytes(content.replace(b"read, search", b"read, search, edit"))
    else:
        target = tmp_path / ".claude/agents/kit-debug.md"
        target.parent.mkdir(parents=True)
        target.write_bytes(content)
    assert apm_native_smoke.native_delivery_failures(
        tmp_path, expected={relative: content}
    ) == [target.relative_to(tmp_path).as_posix()]


def test_native_smoke_uses_unchanged_profile_dependencies_with_local_replacements(
    source_root: Path, tmp_path: Path
) -> None:
    build_profiles.write(source_root)
    consumer = apm_native_smoke.prepare_fixture(
        source_root, workspace=tmp_path / "fixture", targets=("copilot",)
    )
    manifest = json.loads((consumer / "apm.yml").read_bytes())
    assert manifest["$schema"].endswith("/manifest-source-replacements-v1.schema.json")
    assert manifest["dependencies"]["apm"] == [
        "lfr-ai/agent-kit/profiles/shared#v0.1.0"
    ]
    assert manifest["targets"] == ["copilot"]
    assert len(manifest["replace"]) == 4
    for replacement in manifest["replace"]:
        original = source_root / replacement["for"]["path"] / "apm.yml"
        local = consumer / replacement["with"]["path"] / "apm.yml"
        assert local.read_bytes() == original.read_bytes()
    assert not (consumer / ".apm").exists()
    assert not (consumer / ".github").exists()
    assert not (consumer / ".claude").exists()
    policy = json.loads((consumer / "apm-policy.yml").read_bytes())
    assert policy["manifest"] == {
        "required_fields": ["name", "version", "license"],
        "require_explicit_includes": True,
        "scripts": "deny",
    }
    assert policy["security"]["integrity"]["require_hashes"] is True


@pytest.mark.parametrize("tamper_lock", [False, True])
def test_native_smoke_audits_install_and_frozen_replay(
    tmp_path: Path, tamper_lock: bool
) -> None:
    commands: list[list[str]] = []
    expected = {".claude/agents/kit-debug.md": b"canonical metadata and body"}
    lock = tmp_path / "apm.lock.yaml"

    def run(command: list[str], *, cwd: Path, **_kwargs: object) -> None:
        commands.append(command)
        assert cwd == tmp_path
        if command[1] == "lock":
            assert not lock.exists()
            lock.write_bytes(b"lock")
        if command[1] == "install":
            assert lock.is_file()
            for name, content in expected.items():
                target = cwd / name
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(content)
            if tamper_lock and "--frozen" in command:
                lock.write_bytes(b"changed")

    assert (
        apm_native_smoke._exercise(
            tmp_path,
            apm="released-apm",
            env={},
            targets=("claude",),
            expected=expected,
            timeout_seconds=120,
            run_command=run,
        )
        is not tamper_lock
    )
    assert [command[1] for command in commands] == [
        "policy",
        "lock",
        "install",
        "compile",
        "audit",
        "install",
        "audit",
    ]
    assert commands[1] == ["released-apm", "lock", "--target", "claude"]
    assert commands[2] == [
        "released-apm",
        "install",
        "--no-frozen",
        "--target",
        "claude",
        "--no-trust-bin",
        "--policy",
        "./apm-policy.yml",
    ]
    assert commands[-2] == [
        "released-apm",
        "install",
        "--frozen",
        "--target",
        "claude",
        "--no-trust-bin",
        "--policy",
        "./apm-policy.yml",
    ]


@pytest.mark.parametrize("native_only", [False, True])
@pytest.mark.parametrize("native_result", [0, 1])
def test_default_and_native_mode_invoke_real_profile_smoke(
    monkeypatch: pytest.MonkeyPatch, native_only: bool, native_result: int
) -> None:
    calls: list[str] = []

    def native(_root: Path, **kwargs: object) -> int:
        assert kwargs["run_command"] is apm_smoke.run
        assert kwargs["isolate_environment"] is apm_smoke.fixture_environment
        calls.append("native")
        return native_result

    def source(*_args: object, **_kwargs: object) -> int:
        calls.append("source")
        return 0

    monkeypatch.setattr(
        sys, "argv", ["apm-smoke", *(["--native"] if native_only else [])]
    )
    monkeypatch.setattr(apm_smoke, "_source_is_valid", lambda: True)
    monkeypatch.setattr(apm_smoke, "_smoke_apm_executable", lambda: "released-apm")
    monkeypatch.setattr(apm_smoke, "smoke_native_profiles", native)
    monkeypatch.setattr(apm_smoke, "smoke_profile", source)
    assert apm_smoke.main() == native_result
    assert calls == (
        ["native"]
        if native_only or native_result
        else ["native", *(["source"] * len(_SMOKE_SELECTIONS))]
    )


def test_direct_smoke_task_entry_loads_sibling_modules_away_from_checkout(
    tmp_path: Path,
) -> None:
    result = subprocess.run(  # noqa: S603 - fixed interpreter, owned script, help-only
        [sys.executable, str(_ROOT / "scripts/apm_smoke.py"), "--help"],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert "--native" in result.stdout
