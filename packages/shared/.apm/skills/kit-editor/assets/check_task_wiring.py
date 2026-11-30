# /// script
# requires-python = ">=3.13"
# dependencies = []
# ///
"""Check that VS Code tasks which call the Task runner name existing Taskfile targets.

The checker reads a workspace ``tasks.json`` (JSON with comments and trailing commas,
as VS Code accepts) and a ``Taskfile.yml``. Every task whose ``type`` is ``process`` or
``shell`` and whose command is the ``task`` executable must name targets that are
declared under the top-level ``tasks:`` mapping of the Taskfile. The Taskfile is
parsed minimally without a YAML library: only top-level task keys are read.

Findings are printed as ``path:line: message`` and the exit status is 1 when any
finding exists, 2 when inputs cannot be read, and 0 otherwise.
"""

import argparse
from dataclasses import dataclass
from enum import StrEnum, unique
import json
from pathlib import Path
import re
import shlex
import sys

_TASK_EXECUTABLES = frozenset({"task", "task.exe", "go-task", "go-task.exe"})
_RUNNABLE_TYPES = frozenset({"process", "shell"})
_PLATFORM_KEYS = ("windows", "linux", "osx")
_VALUE_FLAGS = frozenset(
    {
        "-d",
        "--dir",
        "-t",
        "--taskfile",
        "-o",
        "--output",
        "--output-group-begin",
        "--output-group-end",
        "-C",
        "--concurrency",
        "-I",
        "--interval",
    }
)
_LISTING_FLAGS = frozenset(
    {"-l", "--list", "-a", "--list-all", "--version", "-h", "--help", "-i", "--init"}
)
_TOP_LEVEL_KEY = re.compile(r"^([A-Za-z_][A-Za-z0-9_-]*):(?:\s|$)")
_NESTED_KEY = re.compile(
    r"""^(?P<indent>[ ]+)(?:"(?P<dq>[^"]+)"|'(?P<sq>[^']+)'|(?P<bare>[^\s#'"][^#]*?)):(?:\s|$)"""
)
_VARIABLE = re.compile(r"\$\{[^}]+\}")
_CLOSING = re.compile(r"\s*[}\]]")
_EXIT_USAGE = 2
_BLOCK_COMMENT_OPEN = "/*"
_BLOCK_COMMENT_CLOSE = "*/"
_SELF_TEST_BAD_FINDINGS = 2


@dataclass(frozen=True, kw_only=True, slots=True)
class Taskfile:
    """Top-level names declared by a Taskfile.

    Attributes:
        tasks: Names declared directly under the top-level ``tasks:`` key.
        includes: Namespaces declared under the top-level ``includes:`` key.
    """

    tasks: frozenset[str]
    includes: frozenset[str]


@dataclass(frozen=True, kw_only=True, slots=True)
class Invocation:
    """One editor task that invokes the Task runner.

    Attributes:
        label: The editor task label, or a positional placeholder.
        line: The 1-based line in ``tasks.json`` where the task label appears.
        targets: Task names passed to the runner, in order.
        dynamic: Arguments containing unresolved editor variables.
        listing: Whether a flag such as ``--list`` makes a target unnecessary.
        cwd: Effective working directory, before editor-variable expansion.
    """

    label: str
    line: int
    targets: tuple[str, ...]
    dynamic: tuple[str, ...]
    listing: bool
    cwd: str


def strip_jsonc(text: str) -> str:
    """Remove comments and trailing commas while preserving line numbers."""
    output: list[str] = []
    index = 0
    while index < len(text):
        if text[index] == '"':
            stop = _string_end(text, index)
            output.append(text[index:stop])
        elif (stop := _comment_end(text, index)) is not None:
            output.append("\n" * text.count("\n", index, stop))
        else:
            stop = index + 1
            output.append(text[index])
        index = stop
    return _drop_trailing_commas("".join(output))


def _string_end(text: str, start: int) -> int:
    """Return the index just past the JSON string opening at ``start``."""
    index = start + 1
    while index < len(text):
        char = text[index]
        if char == "\\":
            index += 1
        index += 1
        if char == '"':
            break
    return min(index, len(text))


def _comment_end(text: str, index: int) -> int | None:
    """Return where a comment starting at ``index`` ends, or ``None``.

    A line comment ends before its newline so the newline is preserved.
    """
    if text.startswith("//", index):
        end = text.find("\n", index)
        return len(text) if end == -1 else end
    if text.startswith(_BLOCK_COMMENT_OPEN, index):
        end = text.find(_BLOCK_COMMENT_CLOSE, index + len(_BLOCK_COMMENT_OPEN))
        return len(text) if end == -1 else end + len(_BLOCK_COMMENT_CLOSE)
    return None


def _drop_trailing_commas(text: str) -> str:
    """Remove commas that directly precede a closing bracket outside strings."""
    output: list[str] = []
    index = 0
    while index < len(text):
        char = text[index]
        if char == '"':
            stop = _string_end(text, index)
            output.append(text[index:stop])
            index = stop
            continue
        if char != "," or not _CLOSING.match(text, index + 1):
            output.append(char)
        index += 1
    return "".join(output)


def parse_taskfile(text: str) -> Taskfile:
    """Return the top-level task names and include namespaces in Taskfile YAML text.

    Only block mappings are understood. Keys may be bare, single-quoted or
    double-quoted, and may contain colons such as ``docs:build``.
    """
    sections: dict[str, set[str]] = {"tasks": set(), "includes": set()}
    current: str | None = None
    child_indent: int | None = None
    for indent, line in _yaml_content_lines(text):
        if indent == 0:
            match = _TOP_LEVEL_KEY.match(line)
            current = match.group(1) if match and match.group(1) in sections else None
            child_indent = None
            continue
        if current is None:
            continue
        if child_indent is None:
            child_indent = indent
        name = _nested_key_name(line) if indent == child_indent else None
        if name is not None:
            sections[current].add(name)
    return Taskfile(
        tasks=frozenset(sections["tasks"]), includes=frozenset(sections["includes"])
    )


def _yaml_content_lines(text: str) -> list[tuple[int, str]]:
    """Return ``(indent, line)`` pairs for non-blank, non-comment lines in order."""
    content: list[tuple[int, str]] = []
    for raw in text.splitlines():
        line = raw.rstrip()
        stripped = line.lstrip()
        if stripped and not stripped.startswith("#"):
            content.append((len(line) - len(stripped), line))
    return content


def _nested_key_name(line: str) -> str | None:
    """Return the mapping key declared by an indented line, if any."""
    nested = _NESTED_KEY.match(line)
    if nested is None:
        return None
    name = nested.group("dq") or nested.group("sq") or nested.group("bare")
    return name.strip()


def _command_words(definition: dict[str, object]) -> list[str] | None:
    """Return the executable and arguments of one task definition."""
    command = definition.get("command")
    if not isinstance(command, str):
        return None
    args = _arguments(definition)
    words = [command, *args]
    if definition.get("type") == "shell" and " " in command.strip():
        try:
            words = [*shlex.split(command), *args]
        except ValueError as error:
            raise TaskInputError(TaskInputIssue.COMMAND_SHAPE) from error
    return words


def targets_from_words(words: list[str]) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """Return Task targets and unverifiable editor-variable arguments from ``words``.

    ``words`` is the executable followed by its arguments; flags, flag values,
    ``NAME=value`` variables and everything after ``--`` are skipped.
    """
    targets: list[str] = []
    dynamic: list[str] = []
    skip_value = False
    for word in words[1:]:
        if skip_value:
            skip_value = False
        elif word == "--":
            break
        elif word.startswith("-"):
            skip_value = word in _VALUE_FLAGS
        elif "=" not in word:
            (dynamic if _VARIABLE.search(word) else targets).append(word)
    return tuple(targets), tuple(dynamic)


def _label_line(text: str, label: str) -> int:
    """Locate the line declaring a label, falling back to the first line."""
    needle = json.dumps(label)
    for number, line in enumerate(text.splitlines(), start=1):
        if needle in line and '"label"' in line:
            return number
    return 1


@unique
class TaskInputIssue(StrEnum):
    """Supported task input validation failures and their stable messages."""

    DOCUMENT_SHAPE = "tasks.json must be an object with a 'tasks' list"
    TASK_SHAPE = "each task and platform override must be an object"
    COMMAND_SHAPE = "an explicit command must be a non-empty, parseable string"
    ARGUMENT_SHAPE = "explicit args must be a list of strings"
    OPTIONS_SHAPE = "options must be an object with string cwd and string env values"
    TYPE_SHAPE = "an explicit task type must be a non-empty string"


class TaskInputError(ValueError):
    """An input violates the task input contract."""

    def __init__(self, issue: TaskInputIssue) -> None:
        """Describe a supported input failure.

        Args:
            issue (TaskInputIssue): The violated input invariant.
        """
        super().__init__(issue.value)


class TaskInputTypeError(TypeError):
    """An input has the wrong Python type for the task input contract."""

    def __init__(self, issue: TaskInputIssue) -> None:
        """Describe a wrong input type.

        Args:
            issue (TaskInputIssue): The violated input invariant.
        """
        super().__init__(issue.value)


def invocations(text: str) -> list[Invocation]:
    """Return each editor task, including platform overrides, that calls Task.

    ``text`` is ``tasks.json`` content with or without comments. Content that is
    not a JSON object with a ``tasks`` list propagates ``ValueError``; a present
    JSON container of the wrong Python type propagates ``TypeError``.
    """
    found: list[Invocation] = []
    document = _task_document(text)
    tasks = document["tasks"]
    if not isinstance(tasks, list):
        raise TaskInputTypeError(TaskInputIssue.DOCUMENT_SHAPE)
    for position, task in enumerate(tasks, start=1):
        if not isinstance(task, dict):
            raise TaskInputTypeError(TaskInputIssue.TASK_SHAPE)
        _validate_definition(task)
        label = task.get("label")
        label = label if isinstance(label, str) else f"task #{position}"
        line = _label_line(text, label)
        for variant in _platform_variants(document, task):
            invocation = _invocation(variant, label=label, line=line)
            if invocation is not None:
                found.append(invocation)
    return found


def _task_document(text: str) -> dict[str, object]:
    """Return a validated ``tasks.json`` document.

    A missing ``tasks`` key raises ``TaskInputError``; a document or ``tasks`` value
    of the wrong type raises ``TaskInputTypeError``.
    """
    document = json.loads(strip_jsonc(text))
    if not isinstance(document, dict):
        raise TaskInputTypeError(TaskInputIssue.DOCUMENT_SHAPE)
    if "tasks" not in document:
        raise TaskInputError(TaskInputIssue.DOCUMENT_SHAPE)
    tasks = document["tasks"]
    if not isinstance(tasks, list):
        raise TaskInputTypeError(TaskInputIssue.DOCUMENT_SHAPE)
    _validate_definition(document)
    return document


def _validate_definition(definition: dict[str, object]) -> None:
    """Reject malformed explicit values with ``TaskInputTypeError``."""
    for key in ("command", "type"):
        if key in definition:
            value = definition[key]
            if not isinstance(value, str) or not value.strip():
                issue = (
                    TaskInputIssue.COMMAND_SHAPE
                    if key == "command"
                    else TaskInputIssue.TYPE_SHAPE
                )
                raise TaskInputTypeError(issue)
    _arguments(definition)
    _validate_options(_options(definition))
    for key in _PLATFORM_KEYS:
        if key in definition:
            _validate_definition(_object(definition[key], TaskInputIssue.TASK_SHAPE))


def _validate_options(value: object) -> None:
    """Reject malformed command options with ``TaskInputTypeError``."""
    if not isinstance(value, dict):
        raise TaskInputTypeError(TaskInputIssue.OPTIONS_SHAPE)
    if "cwd" in value and not isinstance(value["cwd"], str):
        raise TaskInputTypeError(TaskInputIssue.OPTIONS_SHAPE)
    if "env" in value:
        env = value["env"]
        if not isinstance(env, dict) or not all(
            isinstance(item, str) for item in env.values()
        ):
            raise TaskInputTypeError(TaskInputIssue.OPTIONS_SHAPE)
    if "shell" in value:
        _validate_shell(value["shell"])


def _validate_shell(value: object) -> None:
    """Reject malformed shell options with ``TaskInputTypeError``."""
    shell = _object(value, TaskInputIssue.OPTIONS_SHAPE)
    if "executable" in shell and not isinstance(shell["executable"], str):
        raise TaskInputTypeError(TaskInputIssue.OPTIONS_SHAPE)
    _arguments(shell)


def _arguments(definition: dict[str, object]) -> list[str]:
    """Return string arguments or raise ``TaskInputTypeError`` without coercion."""
    args = definition.get("args", [])
    if not isinstance(args, list):
        raise TaskInputTypeError(TaskInputIssue.ARGUMENT_SHAPE)
    result: list[str] = []
    for arg in args:
        if not isinstance(arg, str):
            raise TaskInputTypeError(TaskInputIssue.ARGUMENT_SHAPE)
        result.append(arg)
    return result


def _object(value: object, issue: TaskInputIssue) -> dict[str, object]:
    """Return a mapping or raise ``TaskInputTypeError`` for the named invariant."""
    if not isinstance(value, dict):
        raise TaskInputTypeError(issue)
    return value


def _options(definition: dict[str, object]) -> dict[str, object]:
    """Return options or raise ``TaskInputTypeError`` for an explicit non-object."""
    return _object(definition.get("options", {}), TaskInputIssue.OPTIONS_SHAPE)


def _with_platform(definition: dict[str, object], platform: str) -> dict[str, object]:
    """Apply an OS override, merging options and their environment values."""
    override = _object(definition.get(platform, {}), TaskInputIssue.TASK_SHAPE)
    base_options = _options(definition)
    os_options = _options(override)
    options = {**base_options, **os_options}
    if "env" in base_options and "env" in os_options:
        base_env = _object(base_options["env"], TaskInputIssue.OPTIONS_SHAPE)
        os_env = _object(os_options["env"], TaskInputIssue.OPTIONS_SHAPE)
        options["env"] = {**base_env, **os_env}
    return {**definition, **override, "options": options}


def _platform_variants(
    document: dict[str, object], task: dict[str, object]
) -> list[dict[str, object]]:
    """Apply OS overrides before filling absent task values from global defaults."""
    variants: list[dict[str, object]] = []
    platforms = ["", *(key for key in _PLATFORM_KEYS if key in document or key in task)]
    for platform in platforms:
        defaults = _with_platform(document, platform)
        local = _with_platform(task, platform)
        variant = {**defaults, **local}
        variant["options"] = {**_options(defaults), **_options(local)}
        variant["args"] = _arguments(local)
        if "command" not in local:
            if "dependsOn" in local:
                variant.pop("command", None)
            else:
                variant["args"] = [*_arguments(defaults), *_arguments(local)]
        variants.append(variant)
    return variants


def _invocation(
    variant: dict[str, object], *, label: str, line: int
) -> Invocation | None:
    """Describe one task variant when it runs the Task executable."""
    if variant.get("type", "process") not in _RUNNABLE_TYPES:
        return None
    words = _command_words(variant)
    if not words or Path(words[0]).name.casefold() not in _TASK_EXECUTABLES:
        return None
    targets, dynamic = targets_from_words(words)
    options = _options(variant)
    cwd = options.get("cwd", "${workspaceFolder}")
    if not isinstance(cwd, str):
        raise TaskInputTypeError(TaskInputIssue.OPTIONS_SHAPE)
    return Invocation(
        label=label,
        line=line,
        targets=targets,
        dynamic=dynamic,
        listing=any(word in _LISTING_FLAGS for word in words[1:]),
        cwd=cwd,
    )


def check(
    tasks_text: str,
    taskfile: Taskfile,
    *,
    tasks_path: str,
    allow_dynamic: bool = False,
    verify_includes: bool = False,
) -> list[str]:
    """Report editor tasks whose Task runner targets are not declared.

    Args:
        tasks_text (str): The ``tasks.json`` content.
        taskfile (Taskfile): Names parsed from the Taskfile.
        tasks_path (str): Display path used in findings.
        allow_dynamic (bool): Accept arguments built from editor variables.
        verify_includes (bool): Reject targets in included namespaces, which cannot
            be verified without reading the included Taskfile files.

    Returns:
        list[str]: Sorted ``path:line: message`` findings.
    """
    findings: set[str] = set()
    for item in invocations(tasks_text):
        findings.update(_cwd_findings(item, tasks_path))
        if not allow_dynamic:
            findings.update(
                f"{tasks_path}:{item.line}: task '{item.label}' passes "
                f"unverifiable argument '{word}'"
                for word in item.dynamic
            )
        implicit = () if item.dynamic or item.listing else ("default",)
        names = item.targets or implicit
        for name in names:
            if name in taskfile.tasks:
                continue
            namespace = name.split(":", 1)[0]
            if ":" in name and namespace in taskfile.includes and not verify_includes:
                continue
            findings.add(
                f"{tasks_path}:{item.line}: task '{item.label}' targets "
                f"'{name}', which the Taskfile does not declare"
            )
    return sorted(findings, key=_finding_order)


def _cwd_findings(item: Invocation, tasks_path: str) -> list[str]:
    """Report a Task invocation whose working directory changes the checked file."""
    if item.cwd == "${workspaceFolder}":
        return []
    return [
        (
            f"{tasks_path}:{item.line}: task '{item.label}' must run in the "
            "default workspace folder to check this Taskfile"
        )
    ]


def _finding_order(finding: str) -> tuple[int, str]:
    """Return the leading line number (zero when absent) and the finding text."""
    parts = finding.rsplit(": task ", 1)[0].rsplit(":", 1)
    line = int(parts[1]) if len(parts) > 1 and parts[1].isdigit() else 0
    return line, finding


def self_test() -> list[str]:
    """Return regressions found by parsing and checking in-memory synthetic inputs."""
    taskfile = parse_taskfile(
        'version: "3"\n'
        "includes:\n  docs: ./docs/Taskfile.yml\n"
        "tasks:\n"
        "  default:\n    cmds: [task --list]\n"
        "  verify:\n    desc: Gate\n    cmds:\n      - echo ok\n"
        "  'lint:fix':\n    cmds: [echo fix]\n"
        "  format:check: echo check\n"
        "vars:\n  NAME: value\n"
    )
    failures: list[str] = []
    expected = frozenset({"default", "verify", "lint:fix", "format:check"})
    if taskfile.tasks != expected or taskfile.includes != frozenset({"docs"}):
        failures.append(f"unexpected Taskfile parse: {taskfile}")
    good = (
        '{\n  // comment\n  "version": "2.0.0",\n  "tasks": [\n'
        '    {"label": "Verify", "type": "process", "command": "task",'
        ' "args": ["verify"],},\n'
        '    {"label": "Docs", "type": "shell", "command": "task docs:build"},\n'
        '    {"label": "Default", "type": "process", "command": "task"},\n'
        '    {"label": "List", "type": "process", "command": "task", "args": ["-l"]},\n'
        '    {"label": "Other", "type": "npm", "script": "build"}\n  ]\n}\n'
    )
    if check(good, taskfile, tasks_path="tasks.json"):
        failures.append("declared targets must pass")
    bad = (
        '{"tasks": [\n{"label": "Missing", "command": "task", "args": ["-d", "x",'
        ' "deploy"]},\n{"label": "Input", "command": "task",'
        ' "args": ["${input:name}"]}\n]}\n'
    )
    findings = check(bad, taskfile, tasks_path="tasks.json")
    if len(findings) != _SELF_TEST_BAD_FINDINGS or not findings[0].startswith(
        "tasks.json:2:"
    ):
        failures.append(f"unexpected findings: {findings}")
    if check(
        bad.replace("deploy", "verify"), taskfile, tasks_path="t", allow_dynamic=True
    ):
        failures.append("allowed dynamic arguments must pass")
    inherited = (
        '{"command": "task", "tasks": [{"label": "Inherited", "args": ["missing"]}]}'
    )
    if not check(inherited, taskfile, tasks_path="tasks.json"):
        failures.append("inherited commands must still reject unknown targets")
    return failures


def main(argv: list[str] | None = None) -> int:
    """Check task wiring for one workspace.

    Returns 0 when every target is declared, 1 on findings, 2 on unreadable input.
    """
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--tasks", type=Path, default=Path(".vscode/tasks.json"))
    parser.add_argument("--taskfile", type=Path, default=Path("Taskfile.yml"))
    parser.add_argument(
        "--allow-dynamic",
        action="store_true",
        help="accept arguments containing editor variables such as '${input:x}'",
    )
    parser.add_argument(
        "--verify-includes",
        action="store_true",
        help="fail targets in included namespaces instead of accepting them",
    )
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args(argv)
    if args.self_test:
        failures = self_test()
        sys.stderr.writelines(f"{failure}\n" for failure in failures)
        verdict = "failed" if failures else "passed"
        sys.stdout.write(f"Task wiring checker self-test {verdict}.\n")
        return int(bool(failures))
    try:
        tasks_text = args.tasks.read_text(encoding="utf-8")
        taskfile = parse_taskfile(args.taskfile.read_text(encoding="utf-8"))
        findings = check(
            tasks_text,
            taskfile,
            tasks_path=args.tasks.as_posix(),
            allow_dynamic=args.allow_dynamic,
            verify_includes=args.verify_includes,
        )
    except (
        OSError,
        UnicodeError,
        json.JSONDecodeError,
        TaskInputError,
        TaskInputTypeError,
    ) as error:
        sys.stderr.write(f"Cannot check task wiring: {error}\n")
        return _EXIT_USAGE
    for finding in findings:
        sys.stdout.write(f"{finding}\n")
    if not findings:
        sys.stdout.write(
            f"All Task runner targets in {args.tasks.as_posix()} are declared.\n"
        )
    return int(bool(findings))


if __name__ == "__main__":
    raise SystemExit(main())
