"""Validate this repository's explicit native adapter contract."""

import json
from pathlib import Path
import sys

from scripts.edit_feedback import CLAUDE_EDIT_TOOLS, COPILOT_EDIT_TOOLS

_ROOT = Path(__file__).resolve().parent.parent.parent
_COMMAND = "uv run --locked --no-sync python scripts/session_context.py"
# Post-edit feedback is advisory: it adds findings to the context and never blocks.
_FEEDBACK_COMMAND = "uv run --locked --no-sync python -m scripts.edit_feedback"
# The answer guard returns a turn whose final message lacks the full answer.
_ANSWER_COMMAND = "uv run --locked --no-sync python -m scripts.answer_guard"
# Autonomous Copilot modes render only this tool's summary as the final message.
_COPILOT_COMPLETION_MATCHER = "task_complete"
# Hosts spawn post-tool hooks after every tool unless a matcher limits them to the
# edit tools whose payloads the feedback script reads.
_COPILOT_EDIT_MATCHER = "|".join(COPILOT_EDIT_TOOLS)
_CLAUDE_EDIT_MATCHER = "|".join(CLAUDE_EDIT_TOOLS)
_SESSION_PYTHON = (".venv/Scripts/python.exe", ".venv/bin/python")
_HOOK_TIMEOUT_SECONDS = 10
_FEEDBACK_TIMEOUT_SECONDS = 30
# Dependencies change through a reviewed, audited lock; agents never install ad hoc.
_PACKAGE_INSTALL_DENY = [
    "Bash(pip install *)",
    "Bash(pip3 install *)",
    "Bash(python -m pip install *)",
    "Bash(python3 -m pip install *)",
    "Bash(pipx *)",
    "Bash(uv add *)",
    "Bash(uv pip install *)",
    "Bash(uv tool install *)",
    "Bash(uv tool run *)",
    "Bash(uvx *)",
    "Bash(npm install *)",
    "Bash(npm i *)",
    "Bash(npm exec *)",
    "Bash(npx *)",
    "Bash(pnpm add *)",
    "Bash(pnpm dlx *)",
    "Bash(yarn add *)",
    "Bash(yarn dlx *)",
    "Bash(bun add *)",
    "Bash(bunx *)",
]
# Publishing is human-approved. Pushes and pull requests prompt; force, tags, releases,
# repository settings and credentials are refused. Rules match the usual command
# spelling only: the ruleset and repository-scoped token are the real boundary.
_VERSION_CONTROL_ASK = [
    "Bash(git push *)",
    "Bash(git * push *)",
    "Bash(git reset --hard *)",
    "Bash(git clean *)",
    "Bash(git rebase *)",
    "Bash(git branch -D *)",
    "Bash(gh pr create *)",
    "Bash(gh pr merge *)",
    "Bash(gh pr close *)",
    "Bash(gh pr edit *)",
    "Bash(gh issue create *)",
    "Bash(gh api *)",
]
_VERSION_CONTROL_DENY = [
    "Bash(*git*push*--force*)",
    "Bash(*git*push* -f*)",
    "Bash(*git*push*--delete*)",
    "Bash(*git*push*--mirror*)",
    "Bash(*git*push*--tags*)",
    "Bash(*git*push* +*)",
    # No colon delete-refspec rule: ``:*`` ends a rule as Claude's trailing wildcard,
    # so ``git push origin :branch`` prompts through the push ask rules instead.
    "Bash(*gh*pr merge*--admin*)",
    "Bash(git tag *)",
    "Bash(git config --global *)",
    "Bash(git config --system *)",
    "Bash(gh release *)",
    "Bash(gh repo edit *)",
    "Bash(gh repo delete *)",
    "Bash(gh repo rename *)",
    "Bash(gh secret *)",
    "Bash(gh variable *)",
    "Bash(gh auth *)",
]
# VS Code false rules always require approval; they are not a sandbox.
_PACKAGE_INSTALL_APPROVAL = {
    "/^(pip|pip3|pipx|uvx|npx|bunx)(\\s|$)/": False,
    "/^python[0-9.]*(\\.exe)?\\s+-m\\s+pip\\s+install\\b/": False,
    "/^uv\\s+(add|pip\\s+install|tool\\s+(install|run))\\b/": False,
    "/^(npm|pnpm|yarn|bun)\\s+(add|i|install|exec|dlx|x)\\b/": False,
}
_VERSION_CONTROL_APPROVAL = {
    "/^git\\b.*\\bpush\\b/": False,
    "/^git\\s+(tag|rebase|clean|reset\\s+--hard|branch\\s+-D|config\\s+--(global|system))\\b/": False,
    "/^gh\\s+(pr\\s+(create|merge|close|edit|ready)|issue\\s+(create|edit|close)|release|repo|api|auth|secret|variable)\\b/": False,
}
_TERMINAL_APPROVAL = {**_PACKAGE_INSTALL_APPROVAL, **_VERSION_CONTROL_APPROVAL}
# Documented defaults the workspace relies on but never restates: only a value that
# differs from the default is a finding.
_VSCODE_DEFAULTS = {
    "chat.useAgentSkills": True,
    "chat.useAgentsMdFile": True,
    # Ruff and ty must run the locked versions from the project environment.
    "ruff.importStrategy": "fromEnvironment",
    "ty.importStrategy": "fromEnvironment",
    "python.testing.unittestEnabled": False,
    # MCP servers are explicit opt-in packages; extensions must not add their own.
    "terraform.mcp.server.enable": False,
}
_VSCODE_TOOLCHAIN = {
    "python.defaultInterpreterPath": "${workspaceFolder}/.venv",
    "python.languageServer": "None",
    "python.testing.pytestEnabled": True,
    "ruff.configurationPreference": "filesystemFirst",
    "ty.diagnosticMode": "workspace",
    "chat.useClaudeMdFile": False,
    "chat.mcp.autostart": "never",
    "chat.tools.terminal.autoApprove": _TERMINAL_APPROVAL,
}


def _differs(value: object, expected: object) -> bool:
    """Compare JSON values strictly, so ``0`` never stands in for ``False``."""
    return value != expected or type(value) is not type(expected)


def _vscode_contract(settings: object) -> list[str]:
    """Keep workspace tool ownership and native discovery explicit."""
    if not isinstance(settings, dict):
        return ["VS Code settings must be a JSON object."]
    failures = [
        f"VS Code setting '{name}' differs from the project toolchain/discovery contract."
        for name, expected in _VSCODE_TOOLCHAIN.items()
        if _differs(settings.get(name), expected)
    ]
    python = settings.get("[python]")
    if not isinstance(python, dict) or python.get("editor.defaultFormatter") != (
        "charliermarsh.ruff"
    ):
        failures.append("VS Code Python formatting must be owned by Ruff.")
    failures.extend(
        f"VS Code setting '{name}' must keep its documented default."
        for name, default in _VSCODE_DEFAULTS.items()
        if name in settings and _differs(settings[name], default)
    )
    # Defaults to false; a workspace true would run the mirrored Claude hooks
    # alongside ``.github/hooks``.
    if settings.get("chat.useClaudeHooks", False) is not False:
        failures.append("VS Code Local must not execute mirrored Claude hooks.")
    return failures


def _copilot_hook_failures(root: Path) -> list[str]:
    """Require the reviewed Copilot session, edit-feedback and answer hooks."""
    hooks = root / ".github/hooks"
    # Copilot defaults ``type`` to ``command`` and ``timeoutSec`` to 30, and VS Code
    # Local reads entries without ``type`` as commands, so the entries omit both.
    expected = {
        "answer-guard.json": {
            "preToolUse": [
                {
                    "matcher": _COPILOT_COMPLETION_MATCHER,
                    "command": f"{_ANSWER_COMMAND} copilot",
                    "timeoutSec": _HOOK_TIMEOUT_SECONDS,
                }
            ]
        },
        "session-context.json": {
            "sessionStart": [
                {
                    "command": f"{_COMMAND} copilot",
                    "timeoutSec": _HOOK_TIMEOUT_SECONDS,
                }
            ]
        },
        "edit-feedback.json": {
            "postToolUse": [
                {
                    "matcher": _COPILOT_EDIT_MATCHER,
                    "command": f"{_FEEDBACK_COMMAND} copilot",
                }
            ]
        },
    }
    present = sorted(path.name for path in hooks.glob("*.json"))
    if present != sorted(expected):
        return [f"Copilot hook files {present} differ from the reviewed set."]
    for name, events in expected.items():
        document = json.loads((hooks / name).read_text(encoding="utf-8"))
        if document != {"version": 1, "hooks": events}:
            return ["Copilot hook contract changed without a contract review."]
    return []


def _claude_settings_failures(root: Path) -> list[str]:
    """Require the reviewed Claude hooks and permission defaults."""
    failures: list[str] = []
    settings = json.loads((root / ".claude/settings.json").read_text(encoding="utf-8"))
    if not isinstance(settings, dict):
        return ["Claude settings must be a JSON object."]
    expected_hooks = {
        "SessionStart": [
            {
                "matcher": "startup|resume|clear|compact",
                "hooks": [
                    {
                        "type": "command",
                        "command": f"{_COMMAND} claude",
                        "timeout": _HOOK_TIMEOUT_SECONDS,
                    }
                ],
            }
        ],
        "PostToolUse": [
            {
                "matcher": _CLAUDE_EDIT_MATCHER,
                "hooks": [
                    {
                        "type": "command",
                        "command": f"{_FEEDBACK_COMMAND} claude",
                        "timeout": _FEEDBACK_TIMEOUT_SECONDS,
                    }
                ],
            }
        ],
        "Stop": [
            {
                "hooks": [
                    {
                        "type": "command",
                        "command": f"{_ANSWER_COMMAND} claude",
                        "timeout": _HOOK_TIMEOUT_SECONDS,
                    }
                ],
            }
        ],
    }
    if settings.get("hooks") != expected_hooks:
        failures.append("Claude hook contract changed without a contract review.")
    if settings.get("disableAllHooks", False) is not False:
        failures.append("Claude session hooks must not be disabled (disableAllHooks).")
    if settings.get("permissions") != {
        "defaultMode": "default",
        "ask": _VERSION_CONTROL_ASK,
        "deny": [
            "Read(.env)",
            "Read(.env.*)",
            *_PACKAGE_INSTALL_DENY,
            *_VERSION_CONTROL_DENY,
        ],
    }:
        failures.append("Claude native permission defaults changed.")
    return failures


def check(root: Path) -> list[str]:
    """Find changed policy scope or hook execution ownership."""
    failures = _copilot_hook_failures(root)
    failures.extend(_claude_settings_failures(root))
    vscode = json.loads((root / ".vscode/settings.json").read_text(encoding="utf-8"))
    failures.extend(_vscode_contract(vscode))
    if not (root / "scripts/session_context.py").is_file():
        failures.append("Local session context script is missing.")
    if not (root / "scripts/edit_feedback.py").is_file():
        failures.append("Local edit feedback script is missing.")
    if not (root / "scripts/answer_guard.py").is_file():
        failures.append("Local answer guard script is missing.")
    return failures


def main() -> int:
    """Print native contract failures without changing configuration."""
    try:
        failures = check(_ROOT)
        if not any((_ROOT / name).is_file() for name in _SESSION_PYTHON):
            failures.append(
                "Local Python interpreter is missing. Run task bootstrap to "
                "audit and provision the locked environment; --no-sync hooks never "
                "install dependencies."
            )
    except (OSError, RecursionError, ValueError) as exc:
        sys.stderr.write(f"Native contract cannot be parsed: {exc}\n")
        return 1
    for failure in failures:
        sys.stderr.write(f"{failure}\n")
    if failures:
        return 1
    sys.stdout.write("Repository native adapter contracts passed.\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
