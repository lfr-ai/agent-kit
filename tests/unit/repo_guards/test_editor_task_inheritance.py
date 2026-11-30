"""Native task defaults preserve wrappers and cannot hide invalid invocations."""

from collections.abc import Callable
import json
from pathlib import Path
import runpy

import pytest
from scripts.checks.coverage.editor import editor_task_failures

_ROOT = Path(__file__).resolve().parents[3]
_ASSETS = _ROOT / "packages/shared/.apm/skills/kit-editor/assets"
_TASKFILE = 'version: "3"\ntasks:\n  verify: echo verify\n  test: echo test\n'


@pytest.fixture
def wiring_main() -> Callable[[list[str]], int]:
    main = runpy.run_path(str(_ASSETS / "check_task_wiring.py"))["main"]
    assert callable(main)
    return main


def _workspace(root: Path, document: dict[str, object]) -> list[str]:
    editor = root / ".vscode/tasks.json"
    editor.parent.mkdir(parents=True, exist_ok=True)
    editor.write_text(json.dumps(document), encoding="utf-8")
    taskfile = root / "Taskfile.yml"
    taskfile.write_text(_TASKFILE, encoding="utf-8")
    return ["--tasks", str(editor), "--taskfile", str(taskfile)]


def test_inherited_command_is_checked(
    tmp_path: Path,
    wiring_main: Callable[[list[str]], int],
    capsys: pytest.CaptureFixture[str],
) -> None:
    arguments = _workspace(
        tmp_path,
        {
            "version": "2.0.0",
            "command": "task",
            "tasks": [{"label": "Unknown", "args": ["missing"]}],
        },
    )
    assert wiring_main(arguments) == 1
    assert "targets 'missing'" in capsys.readouterr().out


@pytest.mark.parametrize("platform", ["windows", "linux", "osx"])
def test_global_platform_command_is_checked(
    tmp_path: Path,
    wiring_main: Callable[[list[str]], int],
    platform: str,
    capsys: pytest.CaptureFixture[str],
) -> None:
    arguments = _workspace(
        tmp_path,
        {
            "command": "echo",
            platform: {"command": "task", "args": ["missing"]},
            "tasks": [{"label": "Inherited"}],
        },
    )
    assert wiring_main(arguments) == 1
    assert "targets 'missing'" in capsys.readouterr().out


def test_task_command_overrides_global_platform_command_and_arguments(
    tmp_path: Path, wiring_main: Callable[[list[str]], int]
) -> None:
    arguments = _workspace(
        tmp_path,
        {
            "command": "task",
            "args": ["missing"],
            "windows": {"command": "task.exe", "args": ["also-missing"]},
            "tasks": [
                {
                    "label": "Verify",
                    "type": "process",
                    "command": "task",
                    "args": ["verify"],
                    "windows": {"args": ["test"]},
                }
            ],
        },
    )
    assert wiring_main(arguments) == 0
    assert editor_task_failures(tmp_path) == []


def test_inherited_arguments_precede_task_arguments(
    tmp_path: Path,
    wiring_main: Callable[[list[str]], int],
    capsys: pytest.CaptureFixture[str],
) -> None:
    arguments = _workspace(
        tmp_path,
        {
            "command": "task",
            "args": ["missing"],
            "tasks": [{"label": "Inherited", "args": ["verify"]}],
        },
    )
    assert wiring_main(arguments) == 1
    assert "targets 'missing'" in capsys.readouterr().out


def test_explicit_command_does_not_inherit_global_arguments(
    tmp_path: Path, wiring_main: Callable[[list[str]], int]
) -> None:
    arguments = _workspace(
        tmp_path,
        {
            "command": "task",
            "args": ["missing"],
            "tasks": [{"label": "Default", "type": "process", "command": "task"}],
        },
    )
    (tmp_path / "Taskfile.yml").write_text(
        'version: "3"\ntasks:\n  default: echo default\n', encoding="utf-8"
    )
    assert wiring_main(arguments) == 0


def test_root_guard_does_not_inherit_arguments_for_an_explicit_command(
    tmp_path: Path,
) -> None:
    _workspace(
        tmp_path,
        {
            "args": ["verify"],
            "tasks": [{"label": "No target", "type": "process", "command": "task"}],
        },
    )
    assert editor_task_failures(tmp_path)


@pytest.mark.parametrize("fields", [("command",), ("type",), ("command", "type")])
@pytest.mark.parametrize("scope", ["global", "global-os", "task-os"])
def test_root_guard_requires_task_local_process_fields(
    tmp_path: Path, fields: tuple[str, ...], scope: str
) -> None:
    task: dict[str, object] = {
        "label": "Verify",
        "type": "process",
        "command": "task",
        "args": ["verify"],
    }
    inherited = {field: task.pop(field) for field in fields}
    document: dict[str, object] = {"tasks": [task]}
    if scope == "global":
        document.update(inherited)
    elif scope == "global-os":
        document["windows"] = inherited
    else:
        task["windows"] = inherited
    _workspace(tmp_path, document)
    assert editor_task_failures(tmp_path)


@pytest.mark.parametrize("scope", ["global", "task", "global-os", "task-os"])
@pytest.mark.parametrize(
    "override",
    [
        {"command": None},
        {"command": ""},
        {"type": None},
        {"args": None},
        {"args": ["verify", 1]},
        {"options": None},
        {"options": {"cwd": False}},
        {"options": {"env": []}},
        {"options": {"env": {"MODE": False}}},
        {"windows": None},
    ],
)
def test_invalid_explicit_values_do_not_fall_back(
    tmp_path: Path,
    wiring_main: Callable[[list[str]], int],
    scope: str,
    override: dict[str, object],
) -> None:
    task: dict[str, object] = {
        "label": "Verify",
        "type": "process",
        "command": "task",
        "args": ["verify"],
    }
    document: dict[str, object] = {"command": "task", "tasks": [task]}
    layers = {
        "global": document,
        "task": task,
        "global-os": document.setdefault("linux", {}),
        "task-os": task.setdefault("linux", {}),
    }
    layer = layers[scope]
    assert isinstance(layer, dict)
    layer.update(override)
    arguments = _workspace(tmp_path, document)
    assert wiring_main(arguments) == 2
    assert editor_task_failures(tmp_path)


@pytest.mark.parametrize("scope", ["global", "task", "global-os", "task-os"])
def test_effective_cwd_cannot_select_an_unchecked_taskfile(
    tmp_path: Path, wiring_main: Callable[[list[str]], int], scope: str
) -> None:
    task: dict[str, object] = {
        "label": "Verify",
        "type": "process",
        "command": "task",
        "args": ["verify"],
    }
    document: dict[str, object] = {"tasks": [task]}
    layers = {
        "global": document,
        "task": task,
        "global-os": document.setdefault("linux", {}),
        "task-os": task.setdefault("linux", {}),
    }
    layer = layers[scope]
    assert isinstance(layer, dict)
    layer["options"] = {"cwd": "${fileDirname}"}
    arguments = _workspace(tmp_path, document)
    assert wiring_main(arguments) == 1
    assert any(
        "default workspace folder" in failure
        for failure in editor_task_failures(tmp_path)
    )


def test_task_cwd_wins_over_global_os_default(
    tmp_path: Path, wiring_main: Callable[[list[str]], int]
) -> None:
    arguments = _workspace(
        tmp_path,
        {
            "options": {"cwd": "${fileDirname}"},
            "windows": {"options": {"cwd": "elsewhere"}},
            "tasks": [
                {
                    "label": "Verify",
                    "type": "process",
                    "command": "task",
                    "args": ["verify"],
                    "options": {"cwd": "${workspaceFolder}"},
                    "windows": {"options": {}},
                }
            ],
        },
    )
    assert wiring_main(arguments) == 0
    assert editor_task_failures(tmp_path) == []


def test_empty_task_options_do_not_erase_inherited_cwd(
    tmp_path: Path, wiring_main: Callable[[list[str]], int]
) -> None:
    arguments = _workspace(
        tmp_path,
        {
            "options": {"cwd": "${fileDirname}"},
            "tasks": [
                {
                    "label": "Verify",
                    "type": "process",
                    "command": "task",
                    "args": ["verify"],
                    "options": {},
                }
            ],
        },
    )
    assert wiring_main(arguments) == 1
    assert editor_task_failures(tmp_path)


def test_task_os_cwd_overrides_task_and_global_options(
    tmp_path: Path, wiring_main: Callable[[list[str]], int]
) -> None:
    arguments = _workspace(
        tmp_path,
        {
            "options": {"cwd": "${workspaceFolder}", "env": {"GLOBAL": "value"}},
            "windows": {"options": {"env": {"OS": "value"}}},
            "tasks": [
                {
                    "label": "Verify",
                    "command": "task",
                    "args": ["verify"],
                    "options": {"env": {"TASK": "value"}},
                    "windows": {"options": {"cwd": "${fileDirname}"}},
                }
            ],
        },
    )
    assert wiring_main(arguments) == 1


@pytest.mark.parametrize(
    "shell",
    [None, {"executable": False}, {"args": None}, {"args": [1]}],
)
def test_malformed_shell_options_are_input_errors(
    tmp_path: Path, wiring_main: Callable[[list[str]], int], shell: object
) -> None:
    arguments = _workspace(
        tmp_path,
        {
            "options": {"shell": shell},
            "tasks": [{"label": "Verify", "command": "task", "args": ["verify"]}],
        },
    )
    assert wiring_main(arguments) == 2


def test_non_task_and_dependency_only_entries_remain_out_of_scope(
    tmp_path: Path, wiring_main: Callable[[list[str]], int]
) -> None:
    arguments = _workspace(
        tmp_path,
        {
            "command": "task",
            "args": ["missing"],
            "tasks": [
                {"label": "Npm", "type": "npm", "script": "build"},
                {"label": "Python", "command": "python", "args": ["tool.py"]},
                {"label": "Compound", "dependsOn": ["Npm", "Python"]},
            ],
        },
    )
    assert wiring_main(arguments) == 0


@pytest.mark.parametrize("platform", ["windows", "linux", "osx"])
def test_root_guard_checks_platform_targets_and_commands(
    tmp_path: Path, platform: str
) -> None:
    task: dict[str, object] = {
        "label": "Verify",
        "type": "process",
        "command": "task",
        "args": ["verify"],
        platform: {"args": ["missing"]},
    }
    _workspace(tmp_path, {"tasks": [task]})
    assert any("Taskfile" in item for item in editor_task_failures(tmp_path))
    task[platform] = {"command": "echo"}
    _workspace(tmp_path, {"tasks": [task]})
    assert any("canonical" in item for item in editor_task_failures(tmp_path))


@pytest.mark.parametrize(
    ("path", "labels"),
    [
        (
            _ROOT / ".vscode/tasks.json",
            [
                ("Check", "check"),
                ("Lint", "lint"),
                ("Format", "format"),
                ("Type check", "typecheck"),
                ("Test", "test"),
                ("Test Python matrix (tox)", "test:matrix"),
                ("Pre-commit (all files)", "precommit"),
                ("Verify toolkit", "verify"),
                ("APM smoke", "apm:smoke"),
                ("Bootstrap locked environment", "bootstrap"),
                ("Register agent-kit checkout (Windows)", "checkout:register"),
                ("Commit (Conventional Commits)", "commit"),
                ("Preview version and changelog", "version:preview"),
                ("Prepare version (operator)", "version:prepare"),
                ("Build release artifacts", "release:build"),
            ],
        ),
        (
            _ASSETS / "tasks.json.template",
            [
                ("Verify", "verify"),
                ("Test", "test"),
                ("Lint", "lint"),
                ("Type check", "typecheck"),
                ("Format", "format"),
                ("Bootstrap", "bootstrap"),
            ],
        ),
        (
            _ASSETS / "user-tasks.json.template",
            [
                ("Task: list targets", "--list"),
                ("Task: verify", "verify"),
                ("Task: test", "test"),
            ],
        ),
    ],
)
def test_only_schema_supported_defaults_are_hoisted(
    path: Path, labels: list[tuple[str, str]]
) -> None:
    """Process definitions still require their own ``type`` and ``command``."""
    document = json.loads(path.read_text(encoding="utf-8"))
    assert document["problemMatcher"] == []
    assert "type" not in document
    assert "command" not in document
    assert [(task["label"], task["args"][0]) for task in document["tasks"]] == labels
    for task in document["tasks"]:
        assert task["type"] == "process"
        assert task["command"] == "task"
        assert "problemMatcher" not in task
        assert "options" not in task
        assert "runOptions" not in task


@pytest.mark.parametrize(
    "path",
    [
        _ROOT / ".vscode/tasks.json",
        _ASSETS / "tasks.json.template",
        _ASSETS / "user-tasks.json.template",
    ],
)
def test_effective_task_presentation_and_groups_are_preserved(path: Path) -> None:
    """Inherited presentation keeps every terminal and default build/test choice."""
    document = json.loads(path.read_text(encoding="utf-8"))
    silent = {"Lint", "Format", "Type check"}
    dedicated = {
        "Check",
        "Test",
        "Pre-commit (all files)",
        "Verify toolkit",
        "APM smoke",
        "Bootstrap locked environment",
        "Commit (Conventional Commits)",
        "Verify",
        "Bootstrap",
        "Task: verify",
        "Task: test",
    }
    for task in document["tasks"]:
        label = task["label"]
        expected = {
            "reveal": "always",
            "panel": "shared",
            "clear": False,
            "focus": False,
        }
        if label in silent:
            expected["reveal"] = "silent"
        if label in dedicated:
            expected.update(panel="dedicated", clear=True)
        if label == "Task: list targets":
            expected["clear"] = True
        if label in {"Commit (Conventional Commits)", "Prepare version (operator)"}:
            expected.update(panel="dedicated", focus=True)
        effective = {
            "reveal": "always",
            "panel": "shared",
            "clear": False,
            "focus": False,
            **document.get("presentation", {}),
            **task.get("presentation", {}),
        }
        assert effective == expected, label
        expected_group = {
            "Verify": {"kind": "build", "isDefault": True},
            "Verify toolkit": {"kind": "build", "isDefault": True},
            "Test": {"kind": "test", "isDefault": True},
        }.get(label)
        assert task.get("group") == expected_group, label
