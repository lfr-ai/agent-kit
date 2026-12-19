"""Rendered qualification contracts and shared-render mutation guards."""

from collections.abc import Callable
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import tomllib

from copier import Settings, run_copy
import pytest
from scripts.checks.coverage.editor import editor_task_failures
from tests.integration.starter.rendering import (
    Renders,
    build_once,
    copy_template,
    shared_root,
)
import yaml

_COMMIT = "1234567890abcdef1234567890abcdef12345678"
_TASK_TIMEOUT_SECONDS = 180
_REVIEWED_TYPECHECKER = next(
    requirement
    for requirement in tomllib.loads(
        (Path(__file__).parents[3] / "pyproject.toml").read_text(encoding="utf-8")
    )["dependency-groups"]["dev"]
    if requirement.startswith("ty==")
)

type _Change = Callable[[Path], None]


def _edit(project: Path) -> None:
    (project / "notes.txt").write_text("two\n", encoding="utf-8")


def _add(project: Path) -> None:
    (project / "extra.txt").write_text("extra\n", encoding="utf-8")


def _remove(project: Path) -> None:
    (project / "notes.txt").unlink()


def _add_dir(project: Path) -> None:
    (project / "empty").mkdir()


def _remove_dir(project: Path) -> None:
    shutil.rmtree(project / "sub")


@pytest.fixture
def project(tmp_path: Path) -> tuple[Renders, Path]:
    source = tmp_path / "source"
    source.mkdir()
    (source / "copier.yml").write_text("name:\n  default: sample\n", encoding="utf-8")
    (source / "notes.txt").write_text("one\n", encoding="utf-8")
    (source / "sub").mkdir()
    (source / "sub" / "inner.txt").write_text("inner\n", encoding="utf-8")
    cache = Renders(source, tmp_path / "renders")
    return cache, cache.shared({})


def test_untouched_render_is_not_reported(project: tuple[Renders, Path]) -> None:
    cache, _ = project
    assert cache.mutated() == {}


def test_metadata_only_changes_are_not_reported(project: tuple[Renders, Path]) -> None:
    cache, tree = project
    os.utime(tree / "notes.txt", ns=(1, 1))
    assert cache.mutated() == {}


@pytest.mark.parametrize(
    ("change", "paths"),
    [
        (_edit, ["notes.txt"]),
        (_add, ["extra.txt"]),
        (_remove, ["notes.txt"]),
        (_add_dir, ["empty"]),
        (_remove_dir, ["sub", "sub/inner.txt"]),
    ],
    ids=["edited", "added", "removed", "dir-added", "dir-removed"],
)
def test_content_changes_name_the_changed_paths(
    project: tuple[Renders, Path], change: _Change, paths: list[str]
) -> None:
    cache, tree = project
    change(tree)
    assert list(cache.mutated().values()) == [paths]


def test_build_once_reuses_a_finished_build_and_replaces_an_interrupted_one(
    tmp_path: Path,
) -> None:
    builds: list[Path] = []

    def build(target: Path) -> None:
        builds.append(target)
        target.mkdir()
        (target / "done.txt").write_text("built\n", encoding="utf-8")

    interrupted = tmp_path / "tree"
    interrupted.mkdir()
    (interrupted / "partial.txt").write_text("partial\n", encoding="utf-8")
    # Git writes read-only objects, which an interrupted repository build leaves.
    (interrupted / "partial.txt").chmod(stat.S_IREAD)

    assert build_once(interrupted, build) == interrupted
    assert build_once(interrupted, build) == interrupted
    assert builds == [interrupted]
    assert sorted(path.name for path in interrupted.iterdir()) == ["done.txt"]


@pytest.fixture(params=["django", "fastapi"])
def python_render(renders: Renders, request: pytest.FixtureRequest) -> Path:
    return renders.shared(
        {
            "project_name": "sample",
            "service": "api",
            "framework": request.param,
            "kit_commit": _COMMIT,
        },
        settings=Settings(),
    )


def test_generated_python_declares_reviewed_dev_typechecker(
    python_render: Path,
) -> None:
    project = tomllib.loads(
        (python_render / "pyproject.toml").read_text(encoding="utf-8")
    )
    assert _REVIEWED_TYPECHECKER in project["dependency-groups"]["dev"], (
        "Python API consumers must receive the reviewed ty pin in the default dev group"
    )


# Copier leaves a directory iterator open when a render aborts mid-walk.
@pytest.mark.filterwarnings("ignore::pytest.PytestUnraisableExceptionWarning")
def test_render_fails_clearly_without_a_reviewed_pin(
    tmp_path_factory: pytest.TempPathFactory,
) -> None:
    # A short root keeps the template's Jinja-named directories under MAX_PATH.
    root = shared_root(tmp_path_factory) / "np"
    source = copy_template(root / "src")
    manifest = source / "pyproject.toml"
    text = manifest.read_text(encoding="utf-8")
    assert f'"{_REVIEWED_TYPECHECKER}"' in text
    manifest.write_text(
        text.replace(f'"{_REVIEWED_TYPECHECKER}"', ""), encoding="utf-8"
    )

    with pytest.raises(Exception, match=r"pyproject\.toml has no reviewed ty pin"):
        run_copy(
            str(source),
            root / "app",
            data={"project_name": "sample", "service": "api", "kit_commit": _COMMIT},
            defaults=True,
            quiet=True,
        )


def _reachable_tasks(root: Path, entrypoint: str) -> set[str]:
    """Follow public Task command/dependency references, including web wrappers."""
    tasks = yaml.safe_load((root / "Taskfile.yml").read_text(encoding="utf-8"))["tasks"]
    pending = [entrypoint]
    reached: set[str] = set()
    while pending:
        name = pending.pop()
        if name in reached:
            continue
        assert name in tasks, f"Task {entrypoint} references undefined task {name}"
        reached.add(name)
        task = tasks[name]
        pending.extend(
            command["task"]
            for command in task.get("cmds", [])
            if isinstance(command, dict) and "task" in command
        )
        pending.extend(
            dependency if isinstance(dependency, str) else dependency["task"]
            for dependency in task.get("deps", [])
        )
    return reached


@pytest.mark.parametrize("framework", ["django", "fastapi"])
@pytest.mark.parametrize("web", ["none", "react"])
@pytest.mark.parametrize("ci", ["github", "azure-devops"])
def test_generated_python_verify_and_ci_reach_typecheck(
    renders: Renders, framework: str, web: str, ci: str
) -> None:
    root = renders.shared(
        {
            "project_name": "sample",
            "kind": "fullstack" if web == "react" else "backend",
            "service": "api",
            "framework": framework,
            "web": web,
            "ci": ci,
            "kit_commit": _COMMIT,
        },
        settings=Settings(),
    )
    if ci == "github":
        workflow = yaml.safe_load(
            (root / ".github/workflows/ci.yml").read_text(encoding="utf-8")
        )
        ci_task = workflow["jobs"]["check"]["with"]["task"]
    else:
        pipeline = yaml.safe_load(
            (root / ".azuredevops/pipelines/ci.yml").read_text(encoding="utf-8")
        )
        ci_task = pipeline["extends"]["parameters"]["task"]
    for entrypoint in ("verify", "ci", ci_task):
        assert "typecheck" in _reachable_tasks(root, entrypoint), (
            f"{framework}/{web}/{ci}: {entrypoint} must enforce typecheck"
        )
    tasks = yaml.safe_load((root / "Taskfile.yml").read_text(encoding="utf-8"))["tasks"]
    assert tasks["typecheck"]["internal"] is True
    assert "uv run --locked --no-sync ty check" in tasks["typecheck"]["cmds"], (
        "typecheck must run the reviewed checker with default project scope, "
        "without installing, restricting paths or suppressing errors"
    )
    assert not tasks["typecheck"].get("ignore_error", False), (
        "A failed typecheck must fail verification and CI"
    )


@pytest.mark.parametrize(("kind", "web"), [("backend", "none"), ("frontend", "react")])
def test_generated_non_python_selection_has_no_python_type_gate(
    renders: Renders, kind: str, web: str
) -> None:
    root = renders.shared(
        {
            "project_name": "sample",
            "kind": kind,
            "service": "none",
            "web": web,
            "kit_commit": _COMMIT,
        },
        settings=Settings(),
    )
    project = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))
    dependencies = project["dependency-groups"]["dev"]
    if web == "react":
        assert any(pin.startswith("go-task-bin==") for pin in dependencies), (
            "The reusable Python check runs Task from the locked environment"
        )
    assert not any(
        re.match(r"ty\b", dependency, re.IGNORECASE) for dependency in dependencies
    ), "No-service consumers must not acquire a Python typechecker dependency"
    tasks = yaml.safe_load((root / "Taskfile.yml").read_text(encoding="utf-8"))["tasks"]
    assert "typecheck" not in tasks, (
        "No-service consumers must not acquire a Python gate"
    )
    for entrypoint in ("verify", "ci"):
        assert "typecheck" not in _reachable_tasks(root, entrypoint), (
            f"No-service {entrypoint} must not route through a Python type gate"
        )


@pytest.mark.parametrize(
    ("kind", "service", "web", "ci"),
    [
        ("backend", "none", "none", "github"),
        ("backend", "api", "none", "github"),
        ("backend", "api", "none", "azure-devops"),
        ("frontend", "none", "react", "github"),
        ("fullstack", "api", "react", "github"),
    ],
)
def test_generated_editor_tasks_launch_only_selected_workflows(
    renders: Renders, kind: str, service: str, web: str, ci: str
) -> None:
    root = renders.shared(
        {
            "project_name": "sample",
            "kind": kind,
            "service": service,
            "web": web,
            "kit_commit": _COMMIT,
        },
        settings=Settings(defaults={"ci": ci}),
    )
    assert editor_task_failures(root) == []
    document = json.loads((root / ".vscode/tasks.json").read_text(encoding="utf-8"))
    entries = document["tasks"]
    expected_launchers = {"Verify": "verify"}
    if service == "api":
        expected_launchers.update(
            {"Check": "check", "Test": "test", "Start API": "start"}
        )
    if web == "react":
        expected_launchers.update({"Check web": "web:check", "Start web": "web:dev"})
    if ci == "github":
        expected_launchers.update({"PR: status": "pr", "PR: deliver (operator)": "pr"})
    assert len(entries) == len(expected_launchers)
    assert {entry["label"]: entry["args"][0] for entry in entries} == expected_launchers
    if ci == "github":
        status = next(entry for entry in entries if entry["label"] == "PR: status")
        assert status["args"] == ["pr", "--", "status"]
    assert all(not {"dependsOn", "runOptions"} & entry.keys() for entry in entries)
    default_groups = [
        (entry["group"]["kind"], entry["args"][0])
        for entry in entries
        if entry.get("group", {}).get("isDefault")
    ]
    expected_groups = [("build", "verify")]
    if service == "api":
        expected_groups.append(("test", "test"))
    assert sorted(default_groups) == expected_groups


@pytest.mark.parametrize(
    ("kind", "service", "web", "iac", "ci"),
    [
        ("backend", "none", "none", "none", "github"),
        ("backend", "api", "none", "none", "azure-devops"),
        ("frontend", "none", "react", "none", "github"),
        ("frontend", "none", "react", "none", "azure-devops"),
        ("fullstack", "api", "react", "terraform", "github"),
        ("backend", "api", "none", "bicep", "github"),
        ("frontend", "none", "react", "bicep", "github"),
    ],
)
def test_generated_editor_settings_follow_selected_tooling(
    renders: Renders, kind: str, service: str, web: str, iac: str, ci: str
) -> None:
    root = renders.shared(
        {
            "project_name": "sample",
            "kind": kind,
            "service": service,
            "web": web,
            "iac": iac,
            "kit_commit": _COMMIT,
        },
        settings=Settings(defaults={"ci": ci}),
    )
    vscode = root / ".vscode"
    settings = json.loads((vscode / "settings.json").read_text(encoding="utf-8"))
    extensions = json.loads((vscode / "extensions.json").read_text(encoding="utf-8"))
    recommended = {extension.casefold() for extension in extensions["recommendations"]}
    formatters = {
        key: value["editor.defaultFormatter"].casefold()
        for key, value in settings.items()
        if key.startswith("[")
    }
    active = {
        provider
        for provider in formatters.values()
        if not provider.startswith("vscode.")
    }
    assert active <= recommended
    assert ("[python]" in formatters) == (service == "api")
    assert ("ty.diagnosticMode" in settings) == ("astral-sh.ty" in recommended)
    if service == "api":
        assert settings["python.languageServer"] == "None"
        assert settings["[python]"]["editor.codeActionsOnSave"] == {
            "source.fixAll.ruff": "explicit",
            "source.organizeImports.ruff": "explicit",
        }
    else:
        assert not any(key.startswith(("python.", "ruff.", "ty.")) for key in settings)
    expected_web_formatter = "biomejs.biome" if web == "react" else None
    for language in (
        "javascript",
        "javascriptreact",
        "typescript",
        "typescriptreact",
        "css",
    ):
        assert formatters.get(f"[{language}]") == expected_web_formatter
    assert ("vitest.explorer" in recommended) == (web == "react")
    assert ("[bicep]" in formatters) == (iac == "bicep")
    assert ("[terraform-vars]" in formatters) == (iac == "terraform")
    azure_pipelines = service == "api" and ci == "azure-devops"
    assert ("[azure-pipelines]" in formatters) == azure_pipelines
    assert ("files.associations" in settings) == azure_pipelines
    assert settings["[markdown]"]["files.trimTrailingWhitespace"] is False
    assert settings["chat.defaultConfiguration"] == {"mode": "interactive"}
    assert settings["chat.autoReply"] is False


@pytest.mark.parametrize("provider", ["copilot", "claude"])
def test_generated_verification_checks_copilot_question_defaults(
    renders: Renders, tmp_path: Path, provider: str
) -> None:
    root = renders.copy(
        {"project_name": "sample", "kind": "library", "agent_provider": [provider]},
        tmp_path / "app",
        settings=Settings(),
    )
    tasks = yaml.safe_load((root / "Taskfile.yml").read_text(encoding="utf-8"))["tasks"]
    checker = root / "scripts/check_chat_settings.py"
    commands = tasks["verify"]["cmds"]
    workflow = yaml.safe_load(
        (root / ".github/workflows/ci.yml").read_text(encoding="utf-8")
    )
    run_steps = [step.get("run") for step in workflow["jobs"]["check"]["steps"]]
    check_command = "uv run --locked --no-sync python scripts/check_chat_settings.py"
    if provider == "claude":
        assert not checker.exists()
        assert check_command not in commands
        assert check_command not in run_steps
        return

    assert check_command in commands
    assert check_command in run_steps
    settings = root / ".vscode/settings.json"
    assert _check_chat_settings(checker, settings).returncode == 0

    document = json.loads(settings.read_text(encoding="utf-8"))
    document["chat.defaultConfiguration"]["approvals"] = "allowAll"
    settings.write_text(json.dumps(document), encoding="utf-8")
    assert _check_chat_settings(checker, settings).returncode == 0

    document["chat.autoReply"] = True
    changed = json.dumps(document)
    settings.write_text(changed, encoding="utf-8")
    rejected = _check_chat_settings(checker, settings)
    assert rejected.returncode == 1
    assert "chat.autoReply" in rejected.stderr
    assert settings.read_text(encoding="utf-8") == changed


def test_chat_check_uses_multi_root_window_settings(
    renders: Renders, tmp_path: Path
) -> None:
    root = renders.shared({"project_name": "sample", "kind": "library"})
    checker = root / "scripts/check_chat_settings.py"
    workspace = tmp_path / "consumer.code-workspace"
    workspace.write_text(
        '{"folders": [], "settings": {"chat.autoReply": false, '
        '"chat.defaultConfiguration": {"mode": "interactive"}}}',
        encoding="utf-8",
    )
    assert _check_chat_settings(checker, workspace).returncode == 0

    text = workspace.read_text(encoding="utf-8")
    workspace.write_text(
        text.replace(
            '"chat.autoReply": false', '"chat.autoReply": true, "chat.autoReply": false'
        ),
        encoding="utf-8",
    )
    rejected = _check_chat_settings(checker, workspace)
    assert rejected.returncode == 1
    assert "Duplicate JSON object key" in rejected.stderr


def _check_chat_settings(
    checker: Path, settings: Path
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(  # noqa: S603 - installed interpreter and synthetic paths
        [sys.executable, "-I", str(checker), str(settings)],
        cwd=checker.parent.parent,
        capture_output=True,
        text=True,
        check=False,
        timeout=_TASK_TIMEOUT_SECONDS,
    )


def test_fullstack_task_launchers_dispatch_through_task(
    renders: Renders, tmp_path: Path
) -> None:
    executable = shutil.which("task")
    if executable is None:
        pytest.skip("Task is unavailable")
    root = renders.copy(
        {
            "project_name": "sample",
            "kind": "fullstack",
            "service": "api",
            "web": "react",
            "kit_commit": _COMMIT,
        },
        tmp_path / "app",
        settings=Settings(),
    )
    document = json.loads((root / ".vscode/tasks.json").read_text(encoding="utf-8"))
    launchers = {entry["label"]: entry["args"] for entry in document["tasks"]}
    for label, command in [("Test", "pytest"), ("Check web", "bun run check")]:
        result = subprocess.run(  # noqa: S603 - resolved Task; fixture-owned arguments
            [executable, "--dry", *launchers[label]],
            cwd=root,
            capture_output=True,
            text=True,
            check=False,
            timeout=_TASK_TIMEOUT_SECONDS,
        )
        output = result.stdout + result.stderr
        assert result.returncode == 0, output
        assert command in output
