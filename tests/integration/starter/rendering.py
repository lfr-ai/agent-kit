"""Session cache that runs Copier once per distinct starter answers mapping.

Under xdist the cache lives beside the per-worker base temporary directories, so
each distinct render runs once per session rather than once per worker.
"""

from collections.abc import Callable, Generator, Mapping
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import shutil
import stat
import sys

from copier import Settings, run_copy
from filelock import FileLock
import pytest

_ROOT = Path(__file__).resolve().parents[3]
_CHAT_CHECKER = "packages/shared/.apm/skills/kit-editor/assets/check_chat_settings.py"

# A short digest keeps rendered paths under the Windows MAX_PATH limit.
_DIGEST_LENGTH = 12

type _Snapshot = dict[str, bytes | None]


def copy_template(destination: Path) -> Path:
    """Copy only generator sources into ``destination``, without Git or local state.

    Keep the root tool pins and the shared checker included by the template.
    """
    destination.mkdir(parents=True, exist_ok=True)
    for name in ("copier.yml", "pyproject.toml"):
        shutil.copyfile(_ROOT / name, destination / name)
    shutil.copytree(
        _ROOT / "packages/starter/template", destination / "packages/starter/template"
    )
    asset = destination / _CHAT_CHECKER
    asset.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(_ROOT / _CHAT_CHECKER, asset)
    return destination


def installed_bash() -> str:
    """Return an installed Bash, Git for Windows' on Windows, or skip the test."""
    if sys.platform == "win32":
        git = Path(shutil.which("git") or "")
        candidate = git.parent.parent / "bin/bash.exe"
        executable = str(candidate) if candidate.is_file() else None
    else:
        executable = shutil.which("bash")
    if executable is None:
        pytest.skip("Installed Bash unavailable; no shell installation attempted")
    return executable


def shared_root(factory: pytest.TempPathFactory) -> Path:
    """Return the session directory that every xdist worker of this run shares."""
    base = factory.getbasetemp()
    return base.parent if os.environ.get("PYTEST_XDIST_WORKER") else base


def _clear_read_only(
    function: Callable[[str], object], path: str, _error: BaseException
) -> None:
    """Retry a removal that failed on a read-only file, such as a Git object."""
    Path(path).chmod(stat.S_IWRITE)
    function(path)


def build_once(target: Path, build: Callable[[Path], object]) -> Path:
    """Build ``target`` once per session across worker processes and return it.

    A completion marker beside the tree distinguishes a finished build from one an
    interrupted worker left behind, which the next caller removes and rebuilds.
    """
    done = target.with_name(f"{target.name}.done")
    with FileLock(target.with_name(f"{target.name}.lock")):
        if not done.exists():
            if target.exists():
                shutil.rmtree(target, onexc=_clear_read_only)
            target.parent.mkdir(parents=True, exist_ok=True)
            build(target)
            done.touch()
    return target


def _inside_git_work_tree(path: Path) -> bool:
    """Return whether Git could treat ``path`` as part of a repository."""
    redirected = "GIT_DIR" in os.environ or "GIT_WORK_TREE" in os.environ
    return redirected or any((parent / ".git").exists() for parent in path.parents)


@contextmanager
def _without_git_index_sync(destination: Path) -> Generator[None]:
    """Skip Copier's per-file Git index sync when no repository holds ``destination``.

    The sync only rewrites index modes of tracked files, so outside a repository it
    is a no-op that still spawns Git for every rendered file (about half a second
    each on Windows). Patching by name fails loudly if Copier renames the method.
    """
    if _inside_git_work_tree(destination):
        yield
        return
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(
            "copier._main.Worker._sync_git_index_executable_bit",
            lambda *_: None,
        )
        yield


def _snapshot(root: Path) -> _Snapshot:
    """Map each path to a content digest, and each directory to ``None``.

    Size and modification time are unreliable on Windows: stats can be stale while a
    scanner holds a file open, which flags renders no test touched.
    """
    return {
        path.relative_to(root).as_posix(): (
            hashlib.sha256(path.read_bytes()).digest() if path.is_file() else None
        )
        for path in root.rglob("*")
    }


def _changed(before: _Snapshot, after: _Snapshot) -> list[str]:
    """Return the sorted paths that were added, removed or edited."""
    added = after.keys() - before.keys()
    removed = before.keys() - after.keys()
    edited = {
        name for name in before.keys() & after.keys() if before[name] != after[name]
    }
    return sorted(added | removed | edited)


class Renders:
    """Render each answers mapping once; tests read the tree or copy it to mutate.

    Attributes:
        source: Template copy that every render reads.
    """

    def __init__(self, source: Path, root: Path) -> None:
        self.source = source
        self._root = root
        self._trees: dict[str, tuple[Path, _Snapshot]] = {}

    def shared(
        self, answers: Mapping[str, object], *, settings: Settings | None = None
    ) -> Path:
        """Return the cached render of ``answers``, which callers must not modify."""
        key = json.dumps(
            {"answers": answers, "settings": repr(settings)}, sort_keys=True
        )
        if key not in self._trees:
            digest = hashlib.sha256(key.encode()).hexdigest()[:_DIGEST_LENGTH]

            def render(destination: Path) -> None:
                with _without_git_index_sync(destination):
                    run_copy(
                        str(self.source),
                        destination,
                        data=dict(answers),
                        defaults=True,
                        quiet=True,
                        settings=settings,
                    )

            destination = build_once(self._root / digest / "app", render)
            self._trees[key] = (destination, _snapshot(destination))
        return self._trees[key][0]

    def copy(
        self,
        answers: Mapping[str, object],
        destination: Path,
        *,
        settings: Settings | None = None,
    ) -> Path:
        """Copy the cached render of ``answers`` to ``destination`` for mutation."""
        shutil.copytree(self.shared(answers, settings=settings), destination)
        return destination

    def mutated(self) -> dict[str, list[str]]:
        """Map the cache key of each modified shared render to its changed paths."""
        changes = {
            key: _changed(snapshot, _snapshot(tree))
            for key, (tree, snapshot) in self._trees.items()
        }
        return {key: paths for key, paths in changes.items() if paths}
