"""Rendered qualification contracts and shared-render mutation guards."""

from collections.abc import Callable
import os
from pathlib import Path
import re
import shutil
import stat
import tomllib

from copier import Settings, run_copy
import pytest
from tests.integration.starter.rendering import (
    Renders,
    build_once,
    copy_template,
    shared_root,
)
import yaml

_COMMIT = "1234567890abcdef1234567890abcdef12345678"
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
    assert not any(
        re.match(r"ty\b", dependency, re.IGNORECASE)
        for dependency in project["dependency-groups"]["dev"]
    ), "No-service consumers must not acquire a Python typechecker dependency"
    tasks = yaml.safe_load((root / "Taskfile.yml").read_text(encoding="utf-8"))["tasks"]
    assert "typecheck" not in tasks, (
        "No-service consumers must not acquire a Python gate"
    )
    for entrypoint in ("verify", "ci"):
        assert "typecheck" not in _reachable_tasks(root, entrypoint), (
            f"No-service {entrypoint} must not route through a Python type gate"
        )
