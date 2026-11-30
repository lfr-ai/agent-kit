"""Send a turn back to the agent when its final message is not the full answer."""

import argparse
from enum import StrEnum, auto, unique
import json
import re
import sys
from typing import Final

_MAX_INPUT_CHARS = 1_000_000
# AGENTS.md closes every response with this marker; a message without it is a
# pointer to an answer ("summary below"), not the answer.
_MARKER = re.compile(re.escape("tldr;"), re.IGNORECASE)
# Collapsed turn text is invisible, so naming the answer as elsewhere means it is missing.
_POINTER = re.compile(
    r"\b(?:answer|report|summary|explanation|details|response|message)s?"
    r"\s+(?:is\s+|are\s+)?(?:above|below)\b|\bsee\s+(?:above|below)\b",
    re.IGNORECASE,
)
_DETAILS_BELOW = re.compile(r"details\s+below", re.IGNORECASE)
_DETAILS_INTRO = re.compile(r"[^\n:]*:\s*\n")
# Autonomous Copilot modes render only this tool's summary as the final message;
# the hook matcher must name the same tool.
COMPLETION_TOOL: Final[str] = "task_complete"
_SUMMARY_FIELD = "summary"
_TOOL_NAME_FIELDS = ("toolName", "tool_name")
_ARGUMENT_FIELDS = ("toolArgs", "tool_input")
# The Copilot harness, Copilot CLI and VS Code also run ``.claude/settings.json``
# hooks; their payloads carry ``timestamp``, which Claude Code's payloads lack.
_NON_CLAUDE_FIELD = "timestamp"
_REASON = (
    "The user sees only this final message; hosts collapse earlier turn text. "
    "Rewrite it as the complete answer (findings, changes, exact verification, "
    "limitations, next actions) without pointing above or below, and end with a "
    "short `tldr;`."
)


@unique
class Host(StrEnum):
    """Native hook protocol that receives the verdict."""

    CLAUDE = auto()
    COPILOT = auto()


def complete(message: object) -> bool:
    """Return whether ``message`` is self-contained and carries its ``tldr;``."""
    if not isinstance(message, str):
        return False
    # Search the original text: casefolding can change its length and shift the index.
    marker = _MARKER.search(message)
    if marker is None:
        return False
    for pointer in _POINTER.finditer(message):
        if not _resolved_pointer(message, pointer, marker.start()):
            return False
    return True


def _resolved_pointer(message: str, pointer: re.Match[str], marker: int) -> bool:
    """Return whether a details pointer introduces content before the summary."""
    if not _DETAILS_BELOW.fullmatch(pointer.group()):
        return False
    intro = _DETAILS_INTRO.match(message, pointer.end())
    if intro is None or intro.end() >= marker:
        return False
    return bool(message[intro.end() : marker].strip())


def _first(mapping: dict[str, object], fields: tuple[str, ...]) -> object:
    """Return the value of the first present field, or None when none is present."""
    return next((mapping[field] for field in fields if field in mapping), None)


def _summary(payload: dict[str, object]) -> str | None:
    """Return the completion summary text, or None when the arguments are unreadable."""
    arguments = _first(payload, _ARGUMENT_FIELDS)
    if isinstance(arguments, str):
        try:
            arguments = json.loads(arguments)
        except (RecursionError, ValueError):
            return None
    summary = arguments.get(_SUMMARY_FIELD) if isinstance(arguments, dict) else None
    return summary if isinstance(summary, str) else None


def _copilot_verdict(payload: dict[str, object]) -> dict[str, object] | None:
    """Deny a completion call whose summary is not the full answer."""
    if _first(payload, _TOOL_NAME_FIELDS) != COMPLETION_TOOL:
        return None
    summary = _summary(payload)
    # Copilot caps no repeated denials, so an argument shape change must not
    # refuse every completion; only a readable summary is judged.
    if summary is None:
        sys.stderr.write("answer guard found no readable summary; allowing it\n")
        return None
    if complete(summary):
        return None
    decision = {"permissionDecision": "deny", "permissionDecisionReason": _REASON}
    # Copilot CLI reads the flat fields; VS Code reads the same hook file nested.
    return {
        **decision,
        "hookSpecificOutput": {"hookEventName": "PreToolUse", **decision},
    }


def _claude_verdict(payload: dict[str, object]) -> dict[str, object] | None:
    """Block a stop whose last message is not the full answer, once per turn."""
    # Copilot hosts judge the answer in their own completion hook.
    if _NON_CLAUDE_FIELD in payload:
        return None
    # A second stop after a block must end the turn, or the hook loops forever.
    if payload.get("stop_hook_active") is True:
        return None
    message = payload.get("last_assistant_message")
    # Releases without the field cannot be judged; the policy text still applies.
    if message is None or complete(message):
        return None
    return {"decision": "block", "reason": _REASON}


def verdict(payload: object, *, host: Host) -> dict[str, object] | None:
    """Return the native response that sends the turn back, or None to let it end.

    Args:
        payload (object): Decoded hook input from the host.
        host (Host): Hook protocol that produced the payload.

    Returns:
        dict[str, object] | None: Deny or block response, or None when the final
        message carries its summary or the payload is not a turn-ending event.
    """
    if not isinstance(payload, dict):
        return None
    if host is Host.CLAUDE:
        return _claude_verdict(payload)
    return _copilot_verdict(payload)


def main(argv: list[str] | None = None) -> int:
    """Read a hook payload and print a verdict; unreadable input lets the turn end."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("host", choices=list(Host))
    host = Host(parser.parse_args(argv).host)
    # Copilot denies a tool whose pre-tool hook fails, so a host payload change
    # must not trap the agent in a refused completion; report it and allow.
    try:
        raw = sys.stdin.read(_MAX_INPUT_CHARS + 1)
        if len(raw) > _MAX_INPUT_CHARS:
            sys.stderr.write("answer guard input is too large; allowing the turn\n")
            return 0
        payload: object = json.loads(raw)
    except (RecursionError, OSError, ValueError) as error:
        sys.stderr.write(f"answer guard could not read the hook input: {error}\n")
        return 0
    response = verdict(payload, host=host)
    if response is not None:
        sys.stdout.write(f"{json.dumps(response)}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
