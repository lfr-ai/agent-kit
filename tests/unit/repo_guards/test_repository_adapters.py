"""Contracts for the repository-owned native adapters outside APM ownership."""

import json
from pathlib import Path
import re

import pytest
import scripts.checks.native as native_checker
from scripts.checks.native import check

_ROOT = Path(__file__).resolve().parents[3]
_FILES = (
    ".github/hooks/answer-guard.json",
    ".github/hooks/session-context.json",
    ".github/hooks/edit-feedback.json",
    ".claude/settings.json",
    ".vscode/settings.json",
    "scripts/answer_guard.py",
    "scripts/session_context.py",
    "scripts/edit_feedback.py",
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
        (".github/hooks/answer-guard.json", " --no-sync", ""),
        (".github/hooks/answer-guard.json", "guard copilot", "guard claude"),
        (".github/hooks/answer-guard.json", '"task_complete"', '".*"'),
        (
            ".claude/settings.json",
            "scripts.answer_guard claude",
            "scripts.answer_guard",
        ),
    ],
    ids=["synced", "swapped-host", "widened-matcher", "missing-host"],
)
def test_answer_guard_hooks_are_pinned(
    native_root: Path, relative: str, old: str, new: str
) -> None:
    """The guard runs from the audited environment on completion events only."""
    path = native_root / relative
    text = path.read_text(encoding="utf-8")
    assert old in text
    path.write_text(text.replace(old, new), encoding="utf-8")

    assert any("hook" in finding.lower() for finding in check(native_root))


def test_missing_answer_guard_script_is_reported(native_root: Path) -> None:
    (native_root / "scripts/answer_guard.py").unlink()

    assert "Local answer guard script is missing." in check(native_root)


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
        # Claude reads a final ``:*`` as a trailing wildcard, so no rule can
        # isolate colon-refspec deletes; they prompt like any other push.
        "git push origin :feature",
        "gh pr create --fill",
        "gh pr merge 3 --auto --squash",
        "gh api repos/lfr-ai/agent-kit/pulls",
    ],
)
def test_pushes_and_pull_requests_require_approval_but_are_not_denied(
    command: str,
) -> None:
    """An approved branch push and pull request stay possible, never silent."""
    rules = _claude_rules()
    assert any(_matches(rule, command) for rule in rules["ask"])
    assert not any(_matches(rule, command) for rule in rules["deny"])


@pytest.mark.parametrize(
    "command",
    [
        "git status",
        "git diff",
        "git log --oneline",
        "git switch -c fix/x",
        "git commit -m tag",
    ],
)
def test_local_git_work_is_never_blocked_or_prompted(command: str) -> None:
    """Branching and committing on request must stay frictionless."""
    rules = _claude_rules()
    assert not any(_matches(rule, command) for rule in (*rules["ask"], *rules["deny"]))


@pytest.mark.parametrize(
    "rule", ["Bash(git push *)", "Bash(gh pr create *)", "Bash(gh pr merge *)"]
)
def test_publication_approval_rules_cannot_be_dropped(
    native_root: Path, rule: str
) -> None:
    """Pushing and opening a pull request cannot silently stop asking."""
    path = native_root / ".claude/settings.json"
    settings = json.loads(path.read_text(encoding="utf-8"))
    settings["permissions"]["ask"].remove(rule)
    path.write_text(json.dumps(settings), encoding="utf-8")

    assert any("permission" in finding for finding in check(native_root))


@pytest.mark.parametrize(
    "rule", ["Bash(git tag *)", "Bash(*git*push*--force*)", "Bash(gh release *)"]
)
def test_publication_denials_cannot_be_dropped(native_root: Path, rule: str) -> None:
    """Tags, force pushes and releases cannot be re-enabled by editing settings."""
    path = native_root / ".claude/settings.json"
    settings = json.loads(path.read_text(encoding="utf-8"))
    settings["permissions"]["deny"].remove(rule)
    path.write_text(json.dumps(settings), encoding="utf-8")

    assert any("permission" in finding for finding in check(native_root))


def test_vscode_push_approval_cannot_be_relaxed(native_root: Path) -> None:
    """A workspace auto-approval cannot cover git push or pull-request creation."""
    path = native_root / ".vscode/settings.json"
    settings = json.loads(path.read_text(encoding="utf-8"))
    rules = settings["chat.tools.terminal.autoApprove"]
    rules["/^git\\b.*\\bpush\\b/"] = True
    path.write_text(json.dumps(settings), encoding="utf-8")

    assert any("VS Code" in finding for finding in check(native_root))
