"""Contracts for the repository-owned native adapters outside APM ownership."""

import json
import os
from pathlib import Path
import re
import runpy
import shutil
import subprocess

import pytest
import scripts.checks.native as native_checker
from scripts.checks.native import check

_ROOT = Path(__file__).resolve().parents[2]
_GUARD_SCRIPTS = _ROOT / "packages/shared/.apm/hooks/scripts"
_GUARD = runpy.run_path(str(_GUARD_SCRIPTS / "tool_guard.py"))
_GUARD_POLICY = _GUARD_SCRIPTS / "git-guard.policy"
_PORTABLE_EDITOR_SETTINGS = (
    "packages/shared/.apm/skills/kit-editor/assets/settings.json.template",
)
_STARTER_EDITOR_SETTINGS = "packages/starter/template/.vscode/settings.json.jinja"
_FILES = (
    ".github/hooks/answer-guard.json",
    ".github/hooks/git-guard.json",
    ".github/hooks/session-context.json",
    ".github/hooks/edit-feedback.json",
    ".claude/settings.json",
    ".vscode/settings.json",
    *_PORTABLE_EDITOR_SETTINGS,
    _STARTER_EDITOR_SETTINGS,
    "scripts/answer_guard.py",
    "scripts/session_context.py",
    "scripts/edit_feedback.py",
    "packages/shared/.apm/hooks/scripts/git_guard.py",
)


@pytest.fixture
def native_root(tmp_path: Path) -> Path:
    """Copy only known repository-owned adapter inputs into a synthetic root."""
    for relative in _FILES:
        target = tmp_path / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes((_ROOT / relative).read_bytes())
    return tmp_path


def test_approved_native_contract_passes(native_root: Path) -> None:
    """Known permission and single-hook contracts pass."""
    assert check(native_root) == []


@pytest.mark.parametrize(
    "relative", [".vscode/settings.json", *_PORTABLE_EDITOR_SETTINGS]
)
@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("chat.autoReply", True),
        ("chat.defaultConfiguration", {"mode": "autopilot"}),
        ("chat.defaultConfiguration", {"mode": "interactive", "approvals": "allowAll"}),
        ("chat.defaultConfiguration.mode", "autopilot"),
        ("chat.defaultConfiguration.approvals", "allowAll"),
    ],
)
def test_native_gate_detects_unattended_defaults_in_portable_settings(
    native_root: Path, relative: str, key: str, value: object
) -> None:
    """Portable settings cannot override intentional mode or permission choices."""
    path = native_root / relative
    settings = json.loads(path.read_text(encoding="utf-8"))
    settings[key] = value
    path.write_text(json.dumps(settings), encoding="utf-8")

    assert any(relative in error and key in error for error in check(native_root))


@pytest.mark.parametrize("relative", _PORTABLE_EDITOR_SETTINGS)
@pytest.mark.parametrize("key", ["chat.autoReply", "chat.defaultConfiguration"])
def test_native_gate_detects_removed_interaction_defaults(
    native_root: Path, relative: str, key: str
) -> None:
    """Deleting a default is the most likely drift and must not pass silently."""
    path = native_root / relative
    settings = json.loads(path.read_text(encoding="utf-8"))
    del settings[key]
    path.write_text(json.dumps(settings), encoding="utf-8")

    assert any(relative in error and key in error for error in check(native_root))


@pytest.mark.parametrize(
    ("content", "expected"),
    [("[]", "must be a JSON object"), (None, "settings file is missing")],
    ids=["non-object", "missing"],
)
def test_native_gate_names_unusable_editor_template(
    native_root: Path, content: str | None, expected: str
) -> None:
    relative = _PORTABLE_EDITOR_SETTINGS[0]
    path = native_root / relative
    if content is None:
        path.unlink()
    else:
        path.write_text(content, encoding="utf-8")

    assert any(relative in error and expected in error for error in check(native_root))


def test_native_gate_names_malformed_editor_template(native_root: Path) -> None:
    """JSON parse errors identify the file an operator needs to repair."""
    relative = _PORTABLE_EDITOR_SETTINGS[0]
    (native_root / relative).write_text("{", encoding="utf-8")

    assert any(
        relative in error and "invalid JSON" in error for error in check(native_root)
    )


def test_native_gate_detects_unattended_settings_in_optional_starter_variant(
    native_root: Path,
) -> None:
    path = native_root / _STARTER_EDITOR_SETTINGS
    settings = path.read_text(encoding="utf-8")
    path.write_text(
        settings.replace(
            '"chat.autoReply": false',
            '"chat.autoReply": {% if iac == "terraform" %}true{% else %}false{% endif %}',
        ),
        encoding="utf-8",
    )
    assert any(
        _STARTER_EDITOR_SETTINGS in error and "chat.autoReply" in error
        for error in check(native_root)
    )


@pytest.mark.parametrize(
    ("extra", "expected"),
    [
        ('"chat.autoReply": true,', "Duplicate JSON object key"),
        ('"editor.rulers": [NaN],', "NaN is not a JSON value"),
    ],
)
def test_native_gate_rejects_non_strict_rendered_settings(
    native_root: Path, extra: str, expected: str
) -> None:
    path = native_root / _STARTER_EDITOR_SETTINGS
    settings = path.read_text(encoding="utf-8")
    key = '"chat.autoReply": false'
    assert key in settings
    path.write_text(settings.replace(key, f"{extra}\n  {key}"), encoding="utf-8")
    assert any(
        _STARTER_EDITOR_SETTINGS in error and expected in error
        for error in check(native_root)
    )


@pytest.mark.parametrize("value", [True, 1, 0, "false", None, [], {}])
def test_claude_hooks_cannot_be_disabled_or_ambiguously_configured(
    native_root: Path, value: object
) -> None:
    path = native_root / ".claude/settings.json"
    settings = json.loads(path.read_text(encoding="utf-8"))
    settings["disableAllHooks"] = value
    path.write_text(json.dumps(settings), encoding="utf-8")

    assert any("hook" in finding.lower() for finding in check(native_root))


def test_explicitly_enabled_claude_hooks_are_accepted(native_root: Path) -> None:
    path = native_root / ".claude/settings.json"
    settings = json.loads(path.read_text(encoding="utf-8"))
    settings["disableAllHooks"] = False
    path.write_text(json.dumps(settings), encoding="utf-8")

    assert check(native_root) == []


@pytest.mark.parametrize(
    "relative", [".github/hooks/session-context.json", ".claude/settings.json"]
)
def test_session_hooks_require_no_sync(native_root: Path, relative: str) -> None:
    """Session entry must not synchronize dependencies before the audited bootstrap."""
    path = native_root / relative
    text = path.read_text(encoding="utf-8")
    assert "uv run --locked --no-sync python scripts/session_context.py" in text
    path.write_text(text.replace(" --no-sync", ""), encoding="utf-8")

    assert any("hook" in finding.lower() for finding in check(native_root))


@pytest.mark.parametrize(
    "relative", [".github/hooks/edit-feedback.json", ".claude/settings.json"]
)
def test_edit_feedback_hooks_require_no_sync(native_root: Path, relative: str) -> None:
    """Post-edit feedback never synchronizes dependencies either."""
    path = native_root / relative
    text = path.read_text(encoding="utf-8")
    assert "uv run --locked --no-sync python -m scripts.edit_feedback" in text
    path.write_text(text.replace(" --no-sync", ""), encoding="utf-8")

    assert any("hook" in finding.lower() for finding in check(native_root))


@pytest.mark.parametrize(
    ("relative", "old", "new"),
    [
        (
            ".github/hooks/answer-guard.json",
            "uv run --no-project --offline --no-config",
            "uv run --locked",
        ),
        (".github/hooks/answer-guard.json", "-I scripts/", "scripts/"),
        (".github/hooks/answer-guard.json", "guard.py copilot", "guard.py claude"),
        (".github/hooks/answer-guard.json", '"task_complete"', '".*"'),
        (
            ".claude/settings.json",
            "scripts.answer_guard claude",
            "scripts.answer_guard",
        ),
    ],
    ids=[
        "project-environment",
        "not-isolated",
        "swapped-host",
        "widened-matcher",
        "missing-host",
    ],
)
def test_answer_guard_hooks_are_pinned(
    native_root: Path, relative: str, old: str, new: str
) -> None:
    """The blocking guard runs isolated, without a lock check, on completions only."""
    path = native_root / relative
    text = path.read_text(encoding="utf-8")
    assert old in text
    path.write_text(text.replace(old, new), encoding="utf-8")

    assert any("hook" in finding.lower() for finding in check(native_root))


def test_missing_answer_guard_script_is_reported(native_root: Path) -> None:
    (native_root / "scripts/answer_guard.py").unlink()

    assert "Local answer guard script is missing." in check(native_root)


def test_drifted_copilot_hook_is_named(native_root: Path) -> None:
    """A contract finding names the file so the drift can be fixed directly."""
    path = native_root / ".github/hooks/answer-guard.json"
    path.write_text(
        path.read_text(encoding="utf-8").replace('"timeoutSec": 30', '"timeoutSec": 9'),
        encoding="utf-8",
    )

    expected = (
        ".github/hooks/answer-guard.json: Copilot hook contract changed without a "
        "contract review."
    )
    assert check(native_root) == [expected]


@pytest.mark.parametrize("document", ["[]", "null", '"settings"', "3"])
def test_non_object_claude_settings_are_a_finding(
    native_root: Path, document: str
) -> None:
    """Valid JSON that is not an object is reported instead of crashing the gate."""
    (native_root / ".claude/settings.json").write_text(document, encoding="utf-8")

    assert "Claude settings must be a JSON object." in check(native_root)


def test_deeply_nested_settings_are_reported_as_unparseable(
    native_root: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    nested = "[" * 100_000 + "]" * 100_000
    (native_root / ".vscode/settings.json").write_text(nested, encoding="utf-8")
    monkeypatch.setattr(native_checker, "_ROOT", native_root)

    assert native_checker.main() == 1
    assert "cannot be parsed" in capsys.readouterr().err


@pytest.mark.parametrize(
    ("relative", "old", "new"),
    [
        (".github/hooks/session-context.json", ".py copilot", ".py claude"),
        (".github/hooks/edit-feedback.json", "feedback copilot", "feedback claude"),
        (".claude/settings.json", ".py claude", ".py"),
        (".github/hooks/edit-feedback.json", '"matcher": "edit|', '"matcher": ".*|'),
    ],
    ids=["swapped-session", "swapped-feedback", "missing-host", "widened-matcher"],
)
def test_hook_host_and_matcher_are_pinned(
    native_root: Path, relative: str, old: str, new: str
) -> None:
    """A swapped host, a dropped host, or a widened matcher changes the contract."""
    path = native_root / relative
    text = path.read_text(encoding="utf-8")
    assert old in text
    path.write_text(text.replace(old, new), encoding="utf-8")

    assert any("hook" in finding.lower() for finding in check(native_root))


def test_unreviewed_copilot_hook_files_are_rejected(native_root: Path) -> None:
    """A new hook file cannot run without extending the reviewed contract."""
    extra = native_root / ".github/hooks/extra.json"
    extra.write_text('{"version": 1, "hooks": {}}', encoding="utf-8")

    assert any("reviewed set" in finding for finding in check(native_root))


def test_claude_guard_without_powershell_command_is_rejected(native_root: Path) -> None:
    """Copilot runs a command-only Claude entry in PowerShell, which denies every call."""
    path = native_root / ".claude/settings.json"
    settings = json.loads(path.read_text(encoding="utf-8"))
    del settings["hooks"]["PreToolUse"][0]["hooks"][0]["powershell"]
    path.write_text(json.dumps(settings), encoding="utf-8")

    assert any("hook" in finding.lower() for finding in check(native_root))


def _claude_windows_commands() -> list[str]:
    """Return what the Copilot harness runs in PowerShell for each Claude hook."""
    assets = _ROOT / "packages/shared/.apm/skills/kit-agent-runtime/assets"
    documents = [
        _ROOT / ".claude/settings.json",
        assets / "claude-settings-hooks.json.template",
    ]
    return [
        str(handler.get("powershell", handler["command"]))
        for document in documents
        for groups in json.loads(document.read_text(encoding="utf-8"))["hooks"].values()
        for group in groups
        for handler in group["hooks"]
    ]


_PWSH = shutil.which("pwsh")


@pytest.mark.skipif(_PWSH is None, reason="PowerShell 7 is not installed")
@pytest.mark.parametrize("command", _claude_windows_commands())
def test_claude_hooks_parse_in_powershell(command: str) -> None:
    """A PowerShell parse error surfaces as "hook errored" and blocks every tool."""
    script = (
        "$errors = $null; "
        "[void][System.Management.Automation.Language.Parser]::ParseInput("
        "$env:HOOK_COMMAND, [ref]$null, [ref]$errors); "
        "if ($errors) { $errors | ForEach-Object Message; exit 1 }"
    )
    result = subprocess.run(  # noqa: S603 - resolved PowerShell parses, never runs, the hook
        [str(_PWSH), "-NoProfile", "-NonInteractive", "-Command", script],
        env={**os.environ, "HOOK_COMMAND": command},
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )

    assert result.returncode == 0, result.stdout + result.stderr


def test_copilot_hooks_do_not_depend_on_claude_files() -> None:
    """Copilot cloud reads only ``.github/hooks``, so it must work without ``.claude``."""
    for path in sorted((_ROOT / ".github/hooks").glob("*.json")):
        text = path.read_text(encoding="utf-8")
        assert "CLAUDE" not in text.upper(), path.name


def _copilot_payload(tool: str, arguments: dict[str, str]) -> str:
    return json.dumps(
        {
            "timestamp": 1,
            "cwd": str(_ROOT),
            "toolName": tool,
            "toolArgs": json.dumps(arguments),
        }
    )


@pytest.mark.slow
@pytest.mark.skipif(_PWSH is None, reason="PowerShell 7 is not installed")
@pytest.mark.parametrize(
    ("hook", "tool", "arguments", "denied"),
    [
        ("git-guard.json", "powershell", {"command": "git status"}, False),
        ("git-guard.json", "powershell", {"command": "git push origin main"}, True),
        ("answer-guard.json", "task_complete", {"summary": "Done.\n\ntldr; ok"}, False),
        ("answer-guard.json", "task_complete", {"summary": "See above."}, True),
    ],
    ids=["git-read", "git-push", "answer-complete", "answer-incomplete"],
)
def test_blocking_copilot_hooks_run_without_claude_environment(
    hook: str, tool: str, arguments: dict[str, str], *, denied: bool
) -> None:
    """Each blocking native registration decides alone, with no Claude variables."""
    registration = json.loads(
        (_ROOT / ".github/hooks" / hook).read_text(encoding="utf-8")
    )
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith("CLAUDE")}
    result = subprocess.run(  # noqa: S603 - resolved PowerShell runs the reviewed hook
        [
            str(_PWSH),
            "-NoProfile",
            "-NonInteractive",
            "-Command",
            registration["hooks"]["preToolUse"][0]["powershell"],
        ],
        input=_copilot_payload(tool, arguments),
        cwd=_ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )

    assert result.returncode == 0, result.stderr
    assert ('"deny"' in result.stdout) is denied, result.stdout


def test_missing_local_session_entrypoint_reports_audited_bootstrap(
    native_root: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """The check-only adapter explains how to provision a non-syncing hook."""
    monkeypatch.setattr(native_checker, "_ROOT", native_root)

    assert native_checker.main() == 1
    diagnostic = capsys.readouterr().err
    assert "task bootstrap" in diagnostic
    assert "--no-sync" in diagnostic


@pytest.mark.parametrize("relative", [".venv/Scripts/python.exe", ".venv/bin/python"])
def test_local_session_entrypoint_needs_no_install_or_execution(
    native_root: Path, monkeypatch: pytest.MonkeyPatch, relative: str
) -> None:
    path = native_root / relative
    path.parent.mkdir(parents=True)
    path.write_bytes(b"not executed")
    monkeypatch.setattr(native_checker, "_ROOT", native_root)

    assert native_checker.main() == 0


@pytest.mark.parametrize("pin", [True, "false"])
def test_mirrored_hook_double_execution_is_rejected(
    native_root: Path, pin: object
) -> None:
    """VS Code Local keeps the documented ``false`` default for mirrored Claude hooks."""
    path = native_root / ".vscode/settings.json"
    settings = json.loads(path.read_text(encoding="utf-8"))
    settings["chat.useClaudeHooks"] = pin
    path.write_text(json.dumps(settings), encoding="utf-8")

    assert any("mirrored" in finding for finding in check(native_root))


def test_documented_defaults_are_not_restated(native_root: Path) -> None:
    """The workspace omits values that equal the editor or extension default."""
    settings = json.loads(
        (native_root / ".vscode/settings.json").read_text(encoding="utf-8")
    )

    assert not settings.keys() & {
        *native_checker._VSCODE_DEFAULTS,
        "chat.useClaudeHooks",
    }


def test_permission_widening_is_rejected(native_root: Path) -> None:
    """Native permission drift is not hidden by a passing APM audit."""
    path = native_root / ".claude/settings.json"
    settings = json.loads(path.read_text(encoding="utf-8"))
    settings["permissions"]["allow"] = ["Bash(*)"]
    path.write_text(json.dumps(settings), encoding="utf-8")

    assert any("permission" in finding for finding in check(native_root))


@pytest.mark.parametrize("rule", ["Bash(uv add *)", "Bash(npx *)", "Bash(uvx *)"])
def test_agent_package_install_denials_cannot_be_dropped(
    native_root: Path, rule: str
) -> None:
    """Agents cannot install unreviewed packages outside the audited lockfile."""
    path = native_root / ".claude/settings.json"
    settings = json.loads(path.read_text(encoding="utf-8"))
    settings["permissions"]["deny"].remove(rule)
    path.write_text(json.dumps(settings), encoding="utf-8")

    assert any("permission" in finding for finding in check(native_root))


def test_vscode_package_install_approval_cannot_be_relaxed(native_root: Path) -> None:
    """A workspace auto-approval cannot replace the required installer prompt."""
    path = native_root / ".vscode/settings.json"
    settings = json.loads(path.read_text(encoding="utf-8"))
    rules = settings["chat.tools.terminal.autoApprove"]
    rules[next(iter(rules))] = True
    path.write_text(json.dumps(settings), encoding="utf-8")

    assert any("VS Code" in finding for finding in check(native_root))


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("python.defaultInterpreterPath", "C:\\machine\\python.exe"),
        ("python.languageServer", "Pylance"),
        ("python.testing.unittestEnabled", True),
        ("python.testing.pytestEnabled", False),
        ("python.testing.pytestEnabled", 1),
        ("python.testing.unittestEnabled", 0),
        ("ty.diagnosticMode", "off"),
        ("ruff.importStrategy", "useBundled"),
        ("chat.useClaudeMdFile", True),
        ("chat.useAgentsMdFile", False),
        ("chat.useAgentSkills", False),
        ("chat.mcp.autostart", "newAndOutdated"),
        ("chat.autoReply", True),
        ("chat.autoReply", 0),
        ("chat.defaultConfiguration", {"mode": "autopilot"}),
        ("chat.defaultConfiguration", {}),
        ("terraform.mcp.server.enable", True),
        ("terraform.mcp.server.enable", "false"),
        ("ty.importStrategy", "useBundled"),
        ("python.testing.unittestEnabled", None),
    ],
)
def test_workspace_toolchain_and_discovery_drift_is_rejected(
    native_root: Path, key: str, value: object
) -> None:
    path = native_root / ".vscode/settings.json"
    settings = json.loads(path.read_text(encoding="utf-8"))
    settings[key] = value
    path.write_text(json.dumps(settings), encoding="utf-8")

    assert any("VS Code" in finding for finding in check(native_root))


def test_python_formatter_drift_is_rejected(native_root: Path) -> None:
    path = native_root / ".vscode/settings.json"
    settings = json.loads(path.read_text(encoding="utf-8"))
    settings.setdefault("[python]", {})["editor.defaultFormatter"] = (
        "ms-python.black-formatter"
    )
    path.write_text(json.dumps(settings), encoding="utf-8")

    assert any("VS Code" in finding for finding in check(native_root))


def _claude_rules() -> dict[str, list[str]]:
    permissions = json.loads((_ROOT / ".claude/settings.json").read_text("utf-8"))
    return permissions["permissions"]


def _matches(rule: str, command: str) -> bool:
    """Apply Claude Code's documented Bash wildcard semantics to one rule."""
    pattern = rule.removeprefix("Bash(").removesuffix(")")
    # A final ``:*`` is the legacy spelling of a space-separated trailing wildcard.
    if pattern.endswith(":*"):
        pattern = pattern.removesuffix(":*") + " *"
    expression = ".*".join(re.escape(part) for part in pattern.split("*"))
    if pattern.endswith(" *"):
        expression = expression.removesuffix(r"\ .*") + r"(?:\ .*)?"
    return re.fullmatch(expression, command) is not None


@pytest.mark.parametrize(
    "command",
    [
        "git push --force origin main",
        "git push origin main --force-with-lease",
        "git push -f",
        "git -C . push --force",
        "git push origin --delete feature",
        "git push origin +main",
        "git push --tags",
        "git tag v1.0.0",
        "git config --global user.name x",
        "gh release create v1.0.0",
        "gh repo edit --visibility private",
        "gh auth token",
        "gh pr merge 3 --squash --admin",
    ],
)
def test_irreversible_publication_is_refused(command: str) -> None:
    """Force, tags, releases, settings, credentials and admin merges are denied."""
    assert any(_matches(rule, command) for rule in _claude_rules()["deny"])


@pytest.mark.parametrize(
    "command",
    [
        "git push",
        "git push -u origin fix/kit-skill",
        "git -C ../agent-kit push origin fix/kit-skill",
        "git add -A",
        "git commit -m tag",
        "git stash",
        "git stash push -m wip",
        "git switch -c fix/x",
        "git checkout -b fix/x",
        "git branch fix/x",
        "git restore README.md",
        "git fetch origin",
        "git pull --ff-only",
        "git merge main",
        "git cherry-pick abc123",
        "git worktree add ../x",
        "gh pr create --fill",
        "gh pr merge 3 --auto --squash",
        "gh api -X POST repos/lfr-ai/agent-kit/pulls",
    ],
)
def test_git_and_github_mutations_are_denied(command: str) -> None:
    """Claude denies common Git and GitHub write spellings; the git guard hook is authoritative."""
    assert any(_matches(rule, command) for rule in _claude_rules()["deny"])


@pytest.mark.parametrize(
    "command", ["git status", "git diff", "git log --oneline", "git show HEAD"]
)
def test_git_inspection_is_never_blocked_or_prompted(command: str) -> None:
    rules = _claude_rules()
    assert "ask" not in rules
    assert not any(_matches(rule, command) for rule in rules["deny"])


@pytest.mark.parametrize(
    "rule",
    [
        "Bash(git tag *)",
        "Bash(*git*push*--force*)",
        "Bash(gh release create *)",
        "Bash(git commit *)",
        "Bash(git stash *)",
        "Bash(gh pr create *)",
    ],
)
def test_publication_denials_cannot_be_dropped(native_root: Path, rule: str) -> None:
    """Tags, force pushes and releases cannot be re-enabled by editing settings."""
    path = native_root / ".claude/settings.json"
    settings = json.loads(path.read_text(encoding="utf-8"))
    settings["permissions"]["deny"].remove(rule)
    path.write_text(json.dumps(settings), encoding="utf-8")

    assert any("permission" in finding for finding in check(native_root))


def test_vscode_git_approval_cannot_be_relaxed(native_root: Path) -> None:
    """A workspace auto-approval cannot cover a Git mutation such as push."""
    path = native_root / ".vscode/settings.json"
    settings = json.loads(path.read_text(encoding="utf-8"))
    rules = settings["chat.tools.terminal.autoApprove"]
    rules[next(key for key in rules if key.startswith("/^git"))] = True
    path.write_text(json.dumps(settings), encoding="utf-8")

    assert any("VS Code" in finding for finding in check(native_root))


def test_vscode_rules_are_the_guard_inspection_expressions() -> None:
    """VS Code prompts for exactly what the guard's read-only rules deny."""
    policy = json.loads(_GUARD_POLICY.read_text("utf-8"))
    patterns = {rule["id"]: rule["pattern"] for rule in policy["rules"]}

    assert patterns["git-readonly"] == "\\b" + native_checker._GIT_OUTSIDE_INSPECTION
    assert patterns["github-readonly"].startswith(
        "\\b" + native_checker._GH_OUTSIDE_INSPECTION + "|"
    )
    assert f"(?!{native_checker._SSH_LOCAL_READS})" in patterns["remote-access"]


def _guard_decision(command: str) -> str:
    call = _GUARD["ToolCall"](tool_name="Bash", commands=(command,), paths=())
    return _GUARD["evaluate"](_GUARD["load_policy"](_GUARD_POLICY), call).decision


def _vscode_prompts(command: str) -> bool:
    settings = json.loads((_ROOT / ".vscode/settings.json").read_text("utf-8"))
    rules = settings["chat.tools.terminal.autoApprove"]
    return any(
        re.search(rule[1:-1], command) for rule, approve in rules.items() if not approve
    )


@pytest.mark.parametrize(
    "command",
    [
        "git status",
        "git diff",
        "git log --oneline",
        "git show HEAD",
        "git blame README.md",
        "git ls-files",
        "git rev-parse HEAD",
        "git --no-pager log -1",
        "git log --grep push -n 1",
        "git.exe status",
        "gh pr view 1",
        "gh.exe pr view 1",
        "gh pr checks 1",
        "gh issue list",
        "gh run list",
        "gh release view v1",
        "gh repo view",
        "az group list",
        "az repos pr list --status completed",
        "az pipelines runs list",
        "az account show",
        "terraform plan",
        "kubectl get pods",
        "helm list",
        "docker build .",
        "docker ps",
        "npm run check",
        "glab mr view 1",
        "tea pr list",
        "rsync -av src/ dst/",
        "kubectl get deploy",
        "kubectl get pods -n create",
        "az storage queue list --account-name a",
        "az monitor activity-log list --offset 6h",
        "az rest --url https://management.azure.com/subscriptions",
        "az rest --method get --url https://management.azure.com/x",
        "az devops invoke --area wit --resource workitems",
        "az storage blob download -c c -n b -f out --account-name a",
        "az bicep build -f main.bicep",
        "ssh-keygen -lf key.pub",
        "ssh-add -l",
        "gh api repos/example/project/pulls --jq .[].title",
        "gh api -X GET repos/example/project",
        "gh search issues flaky",
        "gh auth status",
        "gh workflow view ci.yml",
        "gh label list",
        "gh run watch 1",
        "gh auth status --hostname github.com",
        "az rest -m get --url https://management.azure.com/x",
    ],
)
def test_hosts_agree_inspection_is_allowed(command: str) -> None:
    """The guard, Claude and VS Code all leave read-only inspection alone."""
    assert _guard_decision(command) == "allow"
    assert not any(_matches(rule, command) for rule in _claude_rules()["deny"])
    assert not _vscode_prompts(command)


@pytest.mark.parametrize(
    "command",
    [
        "git add -A",
        "git commit -m fix",
        "git push",
        "git -C ../other push",
        "git stash",
        "git switch -c fix/x",
        "git fetch origin",
        "git reset --hard",
        "git tag v1",
        "git config user.name x",
        "git init",
        "git remote add origin https://example.com/x",
        "git submodule update",
        "git worktree add ../x",
        "git bisect start",
        "gh pr create --fill",
        "gh pr checkout 3",
        "gh pr update-branch 3",
        "gh pr merge 3 --squash",
        "gh pr comment 3 --body x",
        "gh issue create",
        "gh api --method DELETE repos/example/project",
        "gh api -X POST repos/example/project/issues",
        "gh api repos/example/project/issues -f title=x",
        "gh api graphql -f query=x",
        "gh auth login",
        "gh auth status --show-token",
        "gh label create bug",
        "gh repo create example",
        "gh repo fork",
        "gh release create v1",
        "gh workflow run ci",
        "gh extension install example/ext",
        "gh secret set TOKEN",
        "gh auth token",
        "ssh deploy@example.com",
        "scp dist.zip deploy@example.com:/tmp",
        "ssh-keygen -t ed25519",
        "ssh-keygen -y -f id",
        "ssh-add ~/.ssh/id_ed25519",
        "ssh-add -D",
        "rsync -a dist/ deploy@web:/srv",
        "az login",
        "az group delete --name rg",
        "az repos pr create --title x",
        "az pipelines run --name ci",
        "az boards work-item update --id 1",
        "az rest --method post --url https://dev.azure.com/x",
        "az rest --method put --url https://management.azure.com/x",
        "az rest --url https://management.azure.com/x --body x",
        "az devops invoke --area wit --resource x --http-method POST",
        "az devops invoke --area wit --resource x --in-file body.json",
        "az aks command invoke -g rg -n aks --command ls",
        "az keyvault secret download --vault-name v -n s -f out",
        "az account get-access-token",
        "az vm deallocate -g rg -n vm",
        "az aks get-credentials -g rg -n aks",
        "terraform apply",
        "azd up",
        "kubectl apply -f app.yaml",
        "kubectl exec -it pod -- sh",
        "helm upgrade app ./chart",
        "docker push example/app",
        "docker login",
        "docker buildx build --push .",
        "podman push example/app",
        "npm publish",
        "uv publish",
        "twine upload dist/example.whl",
        "dotnet nuget push example.nupkg",
        "glab mr create",
        "glab api projects",
        "tea pr merge 1",
    ],
)
def test_hosts_agree_mutations_are_blocked(command: str) -> None:
    """The guard denies, Claude denies and VS Code prompts for the same mutations."""
    assert _guard_decision(command) == "deny"
    assert any(_matches(rule, command) for rule in _claude_rules()["deny"])
    assert _vscode_prompts(command)


@pytest.mark.parametrize(
    "command",
    [
        "gh api -iX DELETE repos/example/project/labels/bug",
        "gh api repos/example/project/issues -if title=x",
        "gh api repos/example/project/issues -t 'gh pr view ' -f title=x",
        "gh api repos/example/project/issues -t 'gh api x' -f title=x",
        "gh auth status -at",
        "az rest -mput --url https://management.azure.com/x -b@rg.json",
        "az rest --meth delete --url https://management.azure.com/x",
        "az devops invoke --area wit --resource x --http post",
    ],
)
def test_guard_denies_bundled_and_abbreviated_writes(command: str) -> None:
    """Claude lists the usual spellings; the hook and VS Code catch the rest."""
    assert _guard_decision(command) == "deny"
    assert _vscode_prompts(command)


def test_guard_denies_sovereign_key_vault_reads() -> None:
    assert (
        _guard_decision(
            "az rest --url https://v.vault.usgovcloudapi.net/secrets/s?api-version=7.4"
        )
        == "deny"
    )
