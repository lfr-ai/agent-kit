"""Editor tasks as thin wrappers over canonical Taskfile targets."""

from __future__ import annotations

from typing import TYPE_CHECKING

import yaml

from agent_kit.core.guards import is_json_object, is_str_list
from scripts.checks.coverage.inputs import read_json

if TYPE_CHECKING:
    from pathlib import Path

_PLATFORMS = ("windows", "linux", "osx")


class _InvalidTaskDefinitionError(TypeError):
    """A validated task definition has an unexpected input type."""


def _mapping(value: object) -> dict[str, object]:
    """Return a mapping or raise ``_InvalidTaskDefinitionError``."""
    if not is_json_object(value):
        raise _InvalidTaskDefinitionError
    return value


def _arguments(value: object) -> list[str]:
    """Return arguments or raise ``_InvalidTaskDefinitionError``."""
    if not is_str_list(value):
        raise _InvalidTaskDefinitionError
    return value


def _definition_failures(definition: dict[str, object]) -> list[str]:
    """Reject malformed explicit wrapper values, even when another layer wins."""
    failures: list[str] = []
    for key in ("type", "command"):
        value = definition.get(key)
        if key in definition and (not isinstance(value, str) or not value.strip()):
            failures.append(f"editor task has invalid explicit {key}")
    if "args" in definition and not is_str_list(definition["args"]):
        failures.append("editor task has invalid explicit args")
    if "options" in definition:
        failures.extend(_options_failures(definition["options"]))
    failures.extend(_override_failures(definition))
    return failures


def _options_failures(options: object) -> list[str]:
    """Reject malformed explicit command options."""
    if not is_json_object(options):
        return ["editor task has invalid explicit options"]
    failures: list[str] = []
    if "cwd" in options and not isinstance(options["cwd"], str):
        failures.append("editor task has invalid explicit options.cwd")
    env = options.get("env")
    if "env" in options and (
        not is_json_object(env)
        or not all(isinstance(value, str) for value in env.values())
    ):
        failures.append("editor task has invalid explicit options.env")
    return failures


def _override_failures(definition: dict[str, object]) -> list[str]:
    """Reject malformed OS overrides, including their explicitly supplied values."""
    failures: list[str] = []
    for platform in _PLATFORMS:
        if platform in definition:
            override = definition[platform]
            if not is_json_object(override):
                failures.append(f"editor task has invalid {platform} override")
            else:
                failures.extend(_definition_failures(override))
    return failures


def _platform_definition(
    definition: dict[str, object], platform: str
) -> dict[str, object]:
    """Resolve an already-validated OS override without discarding base options."""
    override = _mapping(definition.get(platform, {}))
    options = _mapping(definition.get("options", {}))
    os_options = _mapping(override.get("options", {}))
    return {**definition, **override, "options": {**options, **os_options}}


def _effective_task(
    defaults: dict[str, object], task: dict[str, object]
) -> dict[str, object]:
    """Fill task properties from platform-resolved global command defaults."""
    options = _mapping(defaults["options"])
    task_options = _mapping(task["options"])
    effective = {**defaults, **task, "options": {**options, **task_options}}
    task_args = _arguments(task.get("args", []))
    effective["args"] = task_args
    if "command" not in task:
        args = _arguments(defaults.get("args", []))
        effective["args"] = [*args, *task_args]
    return effective


def _editor_task_entry_failures(
    task: object, definitions: dict[str, object]
) -> list[str]:
    """Require one editor task to be a thin wrapper over a Taskfile target.

    Args:
        task (object): Decoded editor task entry.
        definitions (dict[str, object]): Taskfile target definitions by name.

    Returns:
        list[str]: One failure per violated wrapper rule; empty for a valid wrapper.
    """
    if (
        not is_json_object(task)
        or task.get("type") != "process"
        or task.get("command") != "task"
    ):
        return ["editor task is not a thin canonical Task wrapper"]
    failures: list[str] = []
    args = task.get("args")
    if not is_str_list(args) or not args or args[0] not in definitions:
        failures.append("editor task references an unavailable Taskfile target")
    elif len(args) > 1 and args[1] != "--":
        failures.append("editor task must forward extra arguments after --")
    options = task.get("options", {})
    if options not in ({}, {"cwd": "${workspaceFolder}"}):
        failures.append("editor task must run in the default workspace folder")
    return failures


def editor_task_failures(root: Path) -> list[str]:
    """Require editor tasks to delegate to canonical Taskfile targets."""
    tasks: object = read_json(root / ".vscode/tasks.json")
    taskfile = yaml.safe_load((root / "Taskfile.yml").read_text(encoding="utf-8"))
    if not is_json_object(tasks) or not is_json_object(taskfile):
        return ["editor/task definitions cannot be parsed"]
    definitions = taskfile.get("tasks", {})
    if not is_json_object(definitions):
        return ["editor/task definitions cannot be parsed"]
    task_entries = tasks.get("tasks", [])
    if not isinstance(task_entries, list):
        return ["editor/task definitions cannot be parsed"]
    failures = _definition_failures(tasks)
    if failures:
        return failures
    for task in task_entries:
        failures.extend(_task_failures(task, tasks, definitions))
    return failures


def _task_failures(
    task: object, defaults: dict[str, object], definitions: dict[str, object]
) -> list[str]:
    """Validate a wrapper on every configured platform against its Taskfile."""
    if not is_json_object(task):
        return ["editor task is not a thin canonical Task wrapper"]
    if task.get("type") != "process" or task.get("command") != "task":
        return ["editor task requires task-local process type and task command"]
    failures = _definition_failures(task)
    if failures:
        return failures
    platforms = ["", *(key for key in _PLATFORMS if key in defaults or key in task)]
    for platform in platforms:
        effective = _effective_task(
            _platform_definition(defaults, platform),
            _platform_definition(task, platform),
        )
        failures.extend(_editor_task_entry_failures(effective, definitions))
    return failures
