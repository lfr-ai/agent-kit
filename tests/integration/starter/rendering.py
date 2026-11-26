"""Session cache that runs Copier once per distinct starter answers mapping."""

from collections.abc import Mapping
import hashlib
import json
from pathlib import Path
import shutil

from copier import Settings, run_copy
import pytest

_ROOT = Path(__file__).resolve().parents[3]

type _Snapshot = dict[str, bytes | None]


def copy_template(destination: Path) -> Path:
    """Copy only generator sources into ``destination``, without Git or local state."""
    shutil.copyfile(_ROOT / "copier.yml", destination / "copier.yml")
    shutil.copytree(
        _ROOT / "packages/starter/template", destination / "packages/starter/template"
    )
    return destination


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

    def __init__(self, source: Path, factory: pytest.TempPathFactory) -> None:
        self.source = source
        self._factory = factory
        self._trees: dict[str, tuple[Path, _Snapshot]] = {}

    def shared(
        self, answers: Mapping[str, object], *, settings: Settings | None = None
    ) -> Path:
        """Return the cached render of ``answers``, which callers must not modify."""
        key = json.dumps(
            {"answers": answers, "settings": repr(settings)}, sort_keys=True
        )
        if key not in self._trees:
            destination = self._factory.mktemp("render") / "app"
            run_copy(
                str(self.source),
                destination,
                data=dict(answers),
                defaults=True,
                quiet=True,
                settings=settings,
            )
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
