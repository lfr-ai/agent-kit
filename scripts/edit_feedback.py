"""Return lint and convention findings for Python files an agent just edited."""

import argparse
import bisect
from collections.abc import Callable
from enum import StrEnum, auto, unique
from functools import cache
import json
import os
from pathlib import Path, PurePosixPath
import subprocess
import sys
import time
from typing import Final

from ruff import find_ruff_bin

from scripts.checks.conventions import CHECKER, file_options

_ROOT = Path(__file__).resolve().parents[1]
_MAX_INPUT_CHARS = 1_000_000
# Bound JSON-escaped findings below the host limit, including duplicated context.
_MAX_FEEDBACK_CHARS = 4_000
# Claude uses ``tool_input.file_path``; Copilot and VS Code tools use these spellings.
_ARGUMENT_FIELDS = ("tool_input", "toolArgs")
_PATH_FIELDS = ("file_path", "filePath", "path")
_TOOL_NAME_FIELDS = ("tool_name", "toolName")
# ``multi_replace_string_in_file`` lists one path per replacement.
_REPLACEMENTS_FIELD = "replacements"
# ``apply_patch`` sends patch text, as the ``input`` argument in VS Code.
_PATCH_FIELD = "input"
_PATCH_PATH_HEADERS = ("*** Add File: ", "*** Update File: ", "*** Move to: ")
# Write tools whose arguments name the changed files; reads such as ``view`` also
# carry a path and must not replay findings. Each tuple is one host's hook matcher.
CLAUDE_EDIT_TOOLS: Final[tuple[str, ...]] = ("Edit", "Write")
COPILOT_EDIT_TOOLS: Final[tuple[str, ...]] = (
    "edit",
    "create",
    "str_replace_editor",
    "apply_patch",
    "create_file",
    "replace_string_in_file",
    "multi_replace_string_in_file",
    "insert_edit_into_file",
)
EDIT_TOOLS: Final[frozenset[str]] = frozenset((*CLAUDE_EDIT_TOOLS, *COPILOT_EDIT_TOOLS))
# The Copilot harness, Copilot CLI and VS Code also run ``.claude/settings.json``
# hooks; their payloads carry ``timestamp``, which Claude Code's payloads lack.
_NON_CLAUDE_FIELD = "timestamp"
_PYTHON_SUFFIX = ".py"
_TEMPLATE_SUFFIX = ".py.template"
_TRUNCATED = "\n[findings truncated]"
# Hosts kill the hook after 30 s; the gates share one deadline that leaves time for
# `uv run` startup and the response.
_DEADLINE_SECONDS = 20
# Leave room for the executable, quoting and UTF-16 expansion on Windows.
_BATCH_PATH_CHARS = 12_000
_PATH_QUOTING_CHARS = 3
_TIMED_OUT = (
    f"The fast gates did not finish within {_DEADLINE_SECONDS} s; "
    "run `task check` before handoff."
)


@unique
class Host(StrEnum):
    """Native hook protocol that receives the feedback."""

    CLAUDE = auto()
    COPILOT = auto()


def _first(mapping: dict[str, object], fields: tuple[str, ...]) -> object:
    """Return the value of the first present field, or None when none is present."""
    return next((mapping[field] for field in fields if field in mapping), None)


def _patch_paths(patch: str) -> list[str]:
    """Return the added, updated and move-target paths an ``apply_patch`` names."""
    return [
        line.removeprefix(header).strip()
        for line in patch.splitlines()
        for header in _PATCH_PATH_HEADERS
        if line.startswith(header)
    ]


def _argument_paths(arguments: object) -> list[str]:
    """Return the file names in one tool's arguments, decoding JSON text first."""
    if isinstance(arguments, str):
        try:
            arguments = json.loads(arguments)
        except (RecursionError, ValueError):
            # A freeform ``apply_patch`` call may send its patch text directly.
            return _patch_paths(arguments)
    if isinstance(arguments, str):
        return _patch_paths(arguments)
    return _mapping_paths(arguments) if isinstance(arguments, dict) else []


def _mapping_paths(arguments: dict[str, object]) -> list[str]:
    """Return the single path, replacement paths or patch paths of JSON arguments."""
    path = _first(arguments, _PATH_FIELDS)
    if path is not None:
        return [path] if isinstance(path, str) else []
    replacements = arguments.get(_REPLACEMENTS_FIELD)
    if isinstance(replacements, list):
        return [
            path
            for item in replacements
            if isinstance(item, dict)
            and isinstance(path := _first(item, _PATH_FIELDS), str)
        ]
    patch = arguments.get(_PATCH_FIELD)
    return _patch_paths(patch) if isinstance(patch, str) else []


def edited_files(payload: object) -> tuple[Path, ...]:
    """Return the files an edit tool changed, in order; other tools name none."""
    if not isinstance(payload, dict):
        return ()
    tool = _first(payload, _TOOL_NAME_FIELDS)
    if tool is not None and (not isinstance(tool, str) or tool not in EDIT_TOOLS):
        return ()
    arguments = _first(payload, _ARGUMENT_FIELDS)
    names = [name for name in _argument_paths(arguments) if name]
    cwd = payload.get("cwd")
    base = Path(cwd) if isinstance(cwd, str) and cwd else Path.cwd()
    return tuple(base / name for name in dict.fromkeys(names))


def targets(payload: object, *, host: Host) -> bool:
    """Return whether ``payload`` comes from the hook host this run serves.

    Args:
        payload (object): Decoded hook input.
        host (Host): Host named on the hook command line.

    Returns:
        bool: ``False`` for a Copilot or VS Code payload sent to the Claude hook.
    """
    foreign = isinstance(payload, dict) and _NON_CLAUDE_FIELD in payload
    return host is not Host.CLAUDE or not foreign


def _commands(
    resolved: Path, *, root: Path, ruff_bin: Callable[[], str]
) -> list[list[str]]:
    """Return gate prefixes for one resolved file inside ``root``."""
    if not resolved.is_relative_to(root) or not resolved.is_file():
        return []
    python = resolved.suffix == _PYTHON_SUFFIX
    if not python and not resolved.name.endswith(_TEMPLATE_SUFFIX):
        return []
    relative = PurePosixPath(resolved.relative_to(root).as_posix())
    commands: list[list[str]] = []
    if python:
        # Run the binary directly: `python -m ruff` starts it as a grandchild on
        # Windows, which keeps the pipes open after a timeout kills the parent.
        ruff = ruff_bin()
        commands.append([ruff, "check", "--quiet", "--output-format=concise"])
        # Without --quiet a failed check names the file; quiet output is empty.
        commands.append([ruff, "format", "--check"])
    options = file_options(relative)
    if options is not None:
        commands.append([sys.executable, str(CHECKER), *options])
    return commands


def _batches(prefix: tuple[str, ...], files: list[str]) -> list[list[str]]:
    batches: list[list[str]] = []
    size = 0
    for path in files:
        if not batches or size + len(path) > _BATCH_PATH_CHARS:
            batches.append(list(prefix))
            size = 0
        batches[-1].append(path)
        size += len(path) + _PATH_QUOTING_CHARS
    return batches


def report(paths: tuple[Path, ...], *, root: Path = _ROOT) -> str:
    """Run the fast gates for files inside ``root`` under one shared deadline.

    Args:
        paths (tuple[Path, ...]): Edited files; files outside ``root`` or not Python
            yield nothing.
        root (Path): Repository whose gate scope and tools apply.

    Returns:
        str: Concatenated diagnostics, empty when every file is clean or out of scope.
    """

    @cache
    def ruff_bin() -> str:
        return os.fsdecode(find_ruff_bin())

    root = root.resolve()
    groups: dict[tuple[str, ...], list[str]] = {}
    for path in dict.fromkeys(path.resolve() for path in paths):
        for prefix in _commands(path, root=root, ruff_bin=ruff_bin):
            groups.setdefault(tuple(prefix), []).append(str(path))
    commands = [
        command
        for prefix, files in groups.items()
        for command in _batches(prefix, files)
    ]
    return _reports(commands, root=root)


def findings(path: Path, *, root: Path = _ROOT) -> str:
    """Run the fast gates for one file inside ``root`` and return their findings.

    Args:
        path (Path): Edited file; files outside ``root`` or not Python yield nothing.
        root (Path): Repository whose gate scope and tools apply.

    Returns:
        str: Concatenated diagnostics, empty when the file is clean or out of scope.
    """
    return report((path,), root=root)


def _reports(commands: list[list[str]], *, root: Path) -> str:
    """Run gates in order under one deadline and join the output of failures."""
    deadline = time.monotonic() + _DEADLINE_SECONDS
    reports: list[str] = []
    for command in commands:
        report = _run(command, root=root, deadline=deadline)
        if report:
            reports.append(report)
        if report and report.startswith(_TIMED_OUT):
            break
    return "\n".join(reports)


def _run(command: list[str], *, root: Path, deadline: float) -> str | None:
    """Run one fixed gate command and return its output, or None when it passes."""
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        return _TIMED_OUT
    try:
        result = subprocess.run(  # noqa: S603 - fixed gate commands, no shell
            command,
            capture_output=True,
            check=False,
            cwd=root,
            text=True,
            timeout=remaining,
        )
    except subprocess.TimeoutExpired as error:
        # Partial output can be bytes even in text mode and end mid-character.
        parts = [
            part.decode(errors="replace") if isinstance(part, bytes) else part
            for part in (error.stdout, error.stderr)
            if part
        ]
        return "\n".join((_TIMED_OUT, *parts)).rstrip()
    if result.returncode == 0:
        return None
    output = (result.stdout + result.stderr).strip()
    if output:
        return output
    return (
        f"{_check_name(command)} exited with code {result.returncode} without output."
    )


def _check_name(command: list[str]) -> str:
    """Return a safe identity for a fixed gate command."""
    match command[1:]:
        case ["check", "--quiet", *_]:
            return "ruff check"
        case ["format", "--check", *_]:
            return "ruff format"
        case [checker, *_] if checker == str(CHECKER):
            return "conventions"
        case _:
            return "unknown check"


def response(report: str, *, host: Host) -> dict[str, object]:
    """Wrap a findings report in the native post-tool response for ``host``."""
    candidate = report[:_MAX_FEEDBACK_CHARS]
    if len(candidate) < len(report) or len(json.dumps(candidate)) > _MAX_FEEDBACK_CHARS:
        budget = _MAX_FEEDBACK_CHARS - len(json.dumps(_TRUNCATED))
        end = (
            bisect.bisect_right(
                range(len(candidate) + 1),
                budget,
                key=lambda index: len(json.dumps(candidate[:index])),
            )
            - 1
        )
        report = candidate[:end] + _TRUNCATED
    context = f"Fix these findings in the file you just edited:\n{report}"
    nested: dict[str, object] = {
        "hookSpecificOutput": {
            "hookEventName": "PostToolUse",
            "additionalContext": context,
        }
    }
    if host is Host.CLAUDE:
        return nested
    # Copilot CLI reads the flat field; VS Code reads the same hook file nested.
    return {"additionalContext": context, **nested}


def main(argv: list[str] | None = None) -> int:
    """Read a post-tool hook payload and print findings; ``1`` on unusable input."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("host", choices=list(Host))
    host = Host(parser.parse_args(argv).host)
    try:
        raw = sys.stdin.read(_MAX_INPUT_CHARS + 1)
        if len(raw) > _MAX_INPUT_CHARS:
            sys.stderr.write("edit feedback input is too large\n")
            return 1
        payload: object = json.loads(raw)
    except (RecursionError, OSError, ValueError) as error:
        sys.stderr.write(f"edit feedback could not read the hook input: {error}\n")
        return 1
    if not targets(payload, host=host):
        return 0
    paths = edited_files(payload)
    text = report(paths) if paths else ""
    if text:
        sys.stdout.write(f"{json.dumps(response(text, host=host))}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
