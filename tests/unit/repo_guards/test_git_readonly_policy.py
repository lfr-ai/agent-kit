"""Regressions for the Git guard policy delivered with the shared hook."""

from collections.abc import Mapping
import io
import json
from pathlib import Path
import runpy
import subprocess
import sys

import pytest

_SCRIPTS = Path(__file__).resolve().parents[3] / "packages/shared/.apm/hooks/scripts"
_GUARD = runpy.run_path(str(_SCRIPTS / "tool_guard.py"))
_POLICY = _SCRIPTS / "git-guard.policy"
_KIT = "AGENT_KIT_DIR"


@pytest.mark.parametrize(
    "command",
    [
        "git diff",
        "git.exe diff --stat",
        "git --no-pager diff --stat",
        "git --no-optional-locks status --short",
        "git log --oneline -5",
        "git show HEAD",
        "git blame src/example.py",
        "git ls-files",
        "git rev-parse HEAD",
        "gh pr view 1",
        "gh.exe pr view 1",
        "gh run list",
        "python -m pytest",
    ],
)
def test_inspection_does_not_override_native_permission_flow(command: str) -> None:
    """Unmatched calls are not affirmative hook grants."""
    policy = _GUARD["load_policy"](_POLICY)
    call = _GUARD["ToolCall"](tool_name="Bash", commands=(command,), paths=())
    decision = _GUARD["evaluate"](policy, call)

    assert decision.decision == "allow"
    assert _GUARD["render"](decision, "claude") is None


@pytest.mark.parametrize(
    "command",
    [
        "git add .",
        "git commit -m fix",
        "git push",
        "git fetch",
        "git pull --ff-only",
        "git switch -c fix/example",
        "git checkout -b fix/example",
        "git branch fix/example",
        "git stash",
        "git stash push -m wip",
        "git restore src/example.py",
        "git merge feature/example",
        "git rebase main",
        "git cherry-pick abc123",
        "git revert HEAD",
        "git worktree add ../wt",
        "git update-index --add example.py",
        "git -C ../agent-kit add .",
        "git.exe add .",
        'g"i"t add .',
        "git diff-custom",
        "git show-custom HEAD",
        "git diff.exe",
        "git diff --output=changes.patch",
        "git diff --out=changes.patch",
        "git diff -ochanges.patch",
        "git diff --ext-diff",
        "git show --textconv HEAD",
        "git diff > changes.patch",
        "git diff && git add .",
        "git status; git commit -m fix",
        "git status\n git add .",
        "gh api repos/example/project/git/refs",
        "gh pr create --fill",
        "gh pr view-custom 1",
        "gh pr merge --auto",
        "gh release create v1",
        "python -c \"open('.git/index', 'w').write('replacement')\"",
        "Set-Content .git\\config replacement",
    ],
)
def test_git_changes_are_denied_in_both_shell_payloads(command: str) -> None:
    """Git mutations have no approval fallback in the consumer policy."""
    policy = _GUARD["load_policy"](_POLICY)
    for tool in ("Bash", "powershell"):
        call = _GUARD["ToolCall"](tool_name=tool, commands=(command,), paths=())
        assert _GUARD["evaluate"](policy, call).decision == "deny"


@pytest.mark.parametrize(
    ("tool", "path"),
    [
        ("Edit", "project/.git/index"),
        ("apply_patch", "project/.git/refs/heads/main"),
        ("Write", "project/.github/hooks/guard.json"),
        ("edit", "project/.agents/hooks/tool_guard.py"),
        ("create", "project/.claude/settings.json"),
    ],
)
def test_file_tools_cannot_change_git_metadata_or_the_guard(
    tool: str, path: str
) -> None:
    """File-edit tools must not bypass the shell restriction."""
    policy = _GUARD["load_policy"](_POLICY)
    call = _GUARD["ToolCall"](tool_name=tool, commands=(), paths=(path,))

    assert _GUARD["evaluate"](policy, call).decision == "deny"


@pytest.mark.parametrize("runtime", ["claude", "copilot-cli", "vscode"])
def test_git_denials_use_the_existing_native_hook_protocol(runtime: str) -> None:
    """A denial is returned in the selected runtime's decision JSON."""
    payload = json.dumps(
        {"tool_name": "Bash", "tool_input": {"command": "git add ."}}
    ).encode()
    stdout = io.StringIO()
    stderr = io.StringIO()
    code = _GUARD["run_hook"](
        policy_path=_POLICY,
        runtime=runtime,
        fail_mode="closed",
        audit_log=None,
        stdin=io.BytesIO(payload),
        stdout=stdout,
        stderr=stderr,
    )
    output = json.loads(stdout.getvalue())
    body = output if runtime == "copilot-cli" else output["hookSpecificOutput"]

    assert code == 0
    assert body["permissionDecision"] == "deny"
    assert stderr.getvalue() == ""


def test_policy_is_a_separate_fail_closed_enforcement_layer() -> None:
    """The stricter Git policy augments, rather than replaces, baseline rules."""
    policy = _GUARD["load_policy"](_POLICY)

    assert policy.fail_mode == "closed"
    assert policy.mode == "enforce"
    assert len(policy.rules) == 39
    assert any(
        rule.identifier == "azure-pipeline-directory-writes"
        and rule.target == "directory-write-path"
        for rule in policy.rules
    )


def _decide(command: str, *, cwd: str, kit: str | None) -> str:
    policy = _GUARD["load_policy"](_POLICY)
    call = _GUARD["ToolCall"](tool_name="Bash", commands=(command,), paths=(), cwd=cwd)
    environ = {} if kit is None else {_KIT: kit}
    return _GUARD["evaluate"](policy, call, environ).decision


@pytest.mark.parametrize(
    "command",
    [
        "git status",
        "git log --oneline -5",
        "SKIP=ruff pre-commit run --all-files",
        "echo $env:SKIP",
        "cd $env:GIT_DIR",
        "$env:SKIPPER = 'x'",
        "export SKIP_CACHE=1",
        'export PATH="/usr/bin:$PATH"',
        "cat ac.txt; echo $env:SKIP",
    ],
)
def test_kit_checkout_keeps_inspection_and_unrelated_commands(
    command: str, tmp_path: Path
) -> None:
    """Registering the kit checkout relaxes no Git rule; inspection still passes."""
    kit = tmp_path / "kit"
    (kit / "src").mkdir(parents=True)

    assert _decide(command, cwd=str(kit / "src"), kit=str(kit)) == "allow"


@pytest.mark.parametrize(
    "command",
    [
        "git add .",
        "git commit -m fix",
        "git stash",
        "git switch -c fix/example",
        "git fetch origin",
        "git pull --ff-only",
        "git push origin feature/example",
    ],
)
def test_every_checkout_is_read_only(command: str, tmp_path: Path) -> None:
    """Git mutations are denied in the kit checkout, other checkouts and unscoped."""
    kit = tmp_path / "kit"
    other = tmp_path / "other"
    kit.mkdir()
    other.mkdir()

    assert _decide(command, cwd=str(kit), kit=str(kit)) == "deny"
    assert _decide(command, cwd=str(other), kit=str(kit)) == "deny"
    assert _decide(command, cwd=str(kit), kit=None) == "deny"
    assert _decide(command, cwd=str(kit), kit="") == "deny"


@pytest.mark.parametrize(
    "command",
    [
        "git push",
        "git push origin main",
        "git push origin master",
        "git push origin HEAD",
        "git push origin feature/x:main",
        "git push origin feature/x --force",
        "git push --force-with-lease origin feature/x",
        "git push origin +feature/x",
        "git push origin :feature/x",
        "git push origin --delete feature/x",
        "git push origin --all",
        "git push origin --tags",
        "git push origin feature/x --no-verify",
        "git push origin refs/tags/v9.9.9",
        "git push origin refs/heads/main",
        "git push origin tags/v1",
        "git push origin v9.9.9",
        "git push origin 1.2.3",
        "git push --receive-pack=evil origin feature/x",
        "git fetch . HEAD:refs/tags/v0.1.0",
        "git fetch origin +main",
        "git pull origin main:main",
        "git fetch https://example.com/repo",
        "git fetch ../other main",
        "git pull . feature",
        "git fetch origin tag v9",
        "git fetch --force --tags origin",
        "git fetch --upload-pack=evil origin",
        (
            "GIT_CONFIG_COUNT=1 GIT_CONFIG_KEY_0=core.hooksPath "
            "GIT_CONFIG_VALUE_0=x git commit -m x"
        ),
        "GIT_CONFIG_PARAMETERS=x git commit -m x",
        "SKIP=detect-secrets git commit -m x",
        "(SKIP=detect-secrets git commit -m x)",
        'SKIP="ruff, mypy" git commit -m x',
        "SKIP=ruff command git commit -m x",
        "GIT_DIR=../other task check",
        "$env:SKIP = 'ruff'",
        "${env:SKIP}='detect-secrets'",
        "$env:SKIP += ',ruff'",
        "$env:GIT_DIR ??= '../other'",
        "Set-Item env:GIT_CONFIG_COUNT 1",
        "Set-Content env:SKIP ruff",
        "Add-Content env:SKIP ruff",
        "Rename-Item env:FOO SKIP",
        "Copy-Item env:PATH env:SKIP",
        "New-Item -Path env: -Name SKIP -Value ruff",
        "export SKIP=ruff",
        "export SKIP",
        "export FOO=1 SKIP=ruff",
        "declare -x SKIP=ruff",
        "typeset -x GIT_DIR=../other",
        "set -gx SKIP ruff",
        "setx GIT_TRACE 1",
        "PRE_COMMIT_ALLOW_NO_CONFIG=1 git commit -m x",
        "git reset --hard",
        "git tag v1",
        "git commit --no-verify -m x",
        "git commit -n -m x",
        "git commit -an -m x",
        "git commit --no-ver -m x",
        "git commit --no-v",
        "git add . && git push",
    ],
)
def test_kit_checkout_never_publishes_or_skips_hooks(
    command: str, tmp_path: Path
) -> None:
    """Pushing, rewriting history and bypassing hooks stay operator decisions."""
    assert _decide(command, cwd=str(tmp_path), kit=str(tmp_path)) == "deny"


@pytest.mark.parametrize("payload_cwd", [None, 7, ""])
def test_payload_without_working_directory_is_outside_the_kit(
    payload_cwd: object, tmp_path: Path
) -> None:
    """A missing, non-text or empty ``cwd`` never satisfies a directory scope."""
    policy = _GUARD["load_policy"](_POLICY)
    payload: dict[str, object] = {
        "tool_name": "Bash",
        "tool_input": {"command": "git add ."},
    }
    if payload_cwd is not None:
        payload["cwd"] = payload_cwd
    call = _GUARD["extract_call"](payload)

    assert _GUARD["evaluate"](policy, call, {_KIT: str(tmp_path)}).decision == "deny"


def test_explain_without_working_directory_is_outside_the_kit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """``explain`` without ``--cwd`` evaluates the call outside every scope."""
    monkeypatch.setenv(_KIT, str(tmp_path))
    monkeypatch.chdir(tmp_path)
    arguments = ["explain", "--policy", str(_POLICY), "--tool", "Bash"]

    assert _GUARD["main"]([*arguments, "--command", "git add ."]) == 1
    assert capsys.readouterr().out.startswith("deny: ")
    assert _GUARD["main"]([*arguments, "--command", "git status"]) == 0
    assert capsys.readouterr().out == "allow\n"


def test_hook_bypass_is_denied_everywhere(tmp_path: Path) -> None:
    """The bypass rule has no scope, so it applies outside the kit too."""
    assert _decide("git commit --no-verify", cwd=str(tmp_path), kit=None) == "deny"


@pytest.mark.parametrize("tool", ["edit", "create", "apply_patch"])
def test_guard_files_are_read_only_outside_the_kit(tool: str, tmp_path: Path) -> None:
    """An installed guard cannot be edited by the agent it restrains."""
    policy = _GUARD["load_policy"](_POLICY)
    path = ".github/hooks/scripts/shared/scripts/tool_guard.py"
    call = _GUARD["ToolCall"](
        tool_name=tool, commands=(), paths=(path,), cwd=str(tmp_path)
    )

    assert _GUARD["evaluate"](policy, call, {}).decision == "deny"


def _launch(
    payload: Mapping[str, object], kit: Path
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(  # noqa: S603 - fixed interpreter and repository script
        [sys.executable, str(_SCRIPTS / "git_guard.py")],
        input=json.dumps(payload),
        capture_output=True,
        text=True,
        check=False,
        env={_KIT: str(kit), "PATH": ""},
    )


@pytest.mark.parametrize(
    ("command", "denied"),
    [
        ("git status", False),
        ("git fetch origin", True),
        ("git push origin feature/example", True),
        ("git push", True),
        ("git commit --no-verify", True),
        ("pip install sample", True),
    ],
)
def test_launcher_applies_the_policy_beside_it(
    command: str, denied: bool, tmp_path: Path
) -> None:
    """The registered launcher finds its policy without any argument."""
    payload = {
        "toolName": "bash",
        "toolArgs": json.dumps({"command": command}),
        "cwd": str(tmp_path),
    }
    result = _launch(payload, tmp_path)

    assert result.returncode == 0
    assert ("permissionDecision" in result.stdout) is denied


def test_launcher_blocks_unreadable_input(tmp_path: Path) -> None:
    """A malformed payload fails closed instead of allowing the call."""
    result = subprocess.run(  # noqa: S603 - fixed interpreter and repository script
        [sys.executable, str(_SCRIPTS / "git_guard.py")],
        input="{",
        capture_output=True,
        text=True,
        check=False,
        env={_KIT: str(tmp_path), "PATH": ""},
    )

    assert result.returncode != 0


@pytest.mark.parametrize("payload", [b"{", b"[]", b'{"tool_name": false}'])
def test_unreadable_hook_inputs_block_instead_of_granting_access(
    payload: bytes,
) -> None:
    """Malformed inputs produce a blocking status, not an empty success."""
    stdout = io.StringIO()
    stderr = io.StringIO()
    code = _GUARD["run_hook"](
        policy_path=_POLICY,
        runtime="claude",
        fail_mode="closed",
        audit_log=None,
        stdin=io.BytesIO(payload),
        stdout=stdout,
        stderr=stderr,
    )

    assert code == 2
    assert stdout.getvalue() == ""
    assert "blocked" in stderr.getvalue()


def test_missing_git_policy_is_not_a_successful_enforcement_run(
    tmp_path: Path,
) -> None:
    """A missing policy must fail even before a tool input is evaluated."""
    stdout = io.StringIO()
    stderr = io.StringIO()
    code = _GUARD["run_hook"](
        policy_path=tmp_path / "missing.json",
        runtime="claude",
        fail_mode="closed",
        audit_log=None,
        stdin=io.BytesIO(b"{}"),
        stdout=stdout,
        stderr=stderr,
    )

    assert code == 2
    assert stdout.getvalue() == ""
    assert "blocked" in stderr.getvalue()
