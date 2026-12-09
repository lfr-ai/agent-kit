"""Emit bounded, advisory workspace context for native session-start hooks."""

import argparse
from collections.abc import Mapping
from enum import StrEnum, auto, unique
import json
import os
from pathlib import Path
import sys

from agent_kit.core.errors import InputTypeError
from agent_kit.infrastructure.session_context import ENTRY_FILES, session_context

_MAX_CONTEXT_CHARS = 1_000_000
_HOOK_EVENT = "SessionStart"
# The Copilot harness, Copilot CLI and VS Code also run ``.claude/settings.json``
# hooks; their payloads carry ``timestamp``, which Claude Code's payloads lack.
_NON_CLAUDE_FIELD = "timestamp"
# Sync clients rescan every venv, cache and test render; on Windows that starves
# hooks and tests. Warn once per session instead of slowing silently. Windows sets
# these variables to the synced roots of personal and work OneDrive accounts.
_SYNC_ROOT_VARIABLES = ("OneDrive", "OneDriveCommercial", "OneDriveConsumer")
_SYNCED_WARNING = (
    "Warning: this checkout is inside a OneDrive-synced folder, which makes "
    "hooks, installs and tests slow. Tell the user to move it to a Dev Drive "
    "(see docs/devtools.md)."
)


def sync_root(path: Path, env: Mapping[str, str]) -> str | None:
    """Return the OneDrive root that contains ``path``, if any."""
    for variable in _SYNC_ROOT_VARIABLES:
        value = env.get(variable)
        if value and path.is_relative_to(Path(value)):
            return value
    return None


@unique
class Host(StrEnum):
    """Native hook protocol that receives the context."""

    CLAUDE = auto()
    COPILOT = auto()


def response(text: str, *, host: Host) -> dict[str, object]:
    """Wrap session context in the native session-start response for ``host``."""
    nested: dict[str, object] = {
        "hookSpecificOutput": {
            "hookEventName": _HOOK_EVENT,
            "additionalContext": text,
        },
    }
    if host is Host.CLAUDE:
        return nested
    # Copilot CLI reads the flat field; VS Code reads the same hook file nested.
    return {"additionalContext": text, **nested}


def _foreign(payload: object, *, host: Host) -> bool:
    """Return whether a Copilot host sent ``payload`` to the Claude registration."""
    return (
        host is Host.CLAUDE
        and isinstance(payload, dict)
        and _NON_CLAUDE_FIELD in payload
    )


def main(argv: list[str] | None = None) -> int:
    """Read hook JSON and return the native host's context response."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("host", choices=list(Host))
    host = Host(parser.parse_args(argv).host)
    try:
        raw = sys.stdin.read(_MAX_CONTEXT_CHARS + 1)
        if len(raw) > _MAX_CONTEXT_CHARS:
            sys.stderr.write("session context input is too large\n")
            return 1
        payload: object = json.loads(raw)
        # The Copilot registration already adds this context for that session.
        if _foreign(payload, host=host):
            return 0
        context = session_context(payload)
    except (RecursionError, OSError, ValueError, InputTypeError) as error:
        sys.stderr.write(f"session context could not be checked: {error}\n")
        return 1
    text = (
        f"Active workspace: {context.workspace}\n"
        f"Agent entry points: {', '.join(ENTRY_FILES)}."
    )
    if context.missing:
        text += f"\nMissing agent context files: {', '.join(context.missing)}."
    if sync_root(Path(context.workspace), os.environ) is not None:
        text += f"\n{_SYNCED_WARNING}"
    sys.stdout.write(f"{json.dumps(response(text, host=host), ensure_ascii=True)}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
