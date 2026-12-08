"""Repository tree walks that never cross links, and per-run file memoization."""

from collections.abc import Callable, Iterator
from fnmatch import fnmatch
import os
from pathlib import Path
import sys

# Windows marks reparse tags whose target names another path with this bit.
_NAME_SURROGATE = 0x20000000


def is_link(path: Path) -> bool:
    """Return whether ``path`` is a symbolic link or a Windows junction.

    ``Path.is_symlink`` is false for junctions, and ``os.walk`` and ``Path.rglob``
    descend into them, so both checks are needed before following an entry.
    """
    return path.is_symlink() or path.is_junction()


def _sorted_entries(directory: Path) -> list[os.DirEntry[str]]:
    """List ``directory`` by name; an unreadable folder is empty, as in ``Path.walk``."""
    try:
        with os.scandir(directory) as listing:
            return sorted(listing, key=lambda entry: entry.name)
    except OSError:
        return []


def _entry_is_link(entry: os.DirEntry[str]) -> bool:
    """Return whether a listed entry is a symbolic link or a Windows junction."""
    return entry.is_symlink() or entry.is_junction()


def _redirects(entry: os.DirEntry[str]) -> bool:
    """Return whether a listed entry is a link or another name-surrogate reparse point."""
    if _entry_is_link(entry):
        return True
    if sys.platform != "win32":
        return False
    return bool(entry.stat(follow_symlinks=False).st_reparse_tag & _NAME_SURROGATE)


def _walk_unlinked(directory: Path) -> Iterator[Path]:
    """Yield regular files depth-first in sorted order without entering links."""
    folders: list[Path] = []
    for entry in _sorted_entries(directory):
        if _entry_is_link(entry):
            continue
        if entry.is_dir(follow_symlinks=False):
            folders.append(directory / entry.name)
        elif entry.is_file(follow_symlinks=False):
            yield directory / entry.name
    for folder in folders:
        yield from _walk_unlinked(folder)


def unlinked_files(root: Path, pattern: str) -> Iterator[Path]:
    """Yield files under ``root`` whose name matches ``pattern``, in sorted order.

    Linked directories are not entered and linked files are not yielded, so a
    link cannot pull content from outside the repository into a check.

    Args:
        root (Path): Directory to search; nothing is yielded when it is absent or linked.
        pattern (str): ``fnmatch`` pattern applied to each file name.

    Yields:
        Path: Matching regular files beneath ``root``.
    """
    if is_link(root):
        return
    for path in _walk_unlinked(root):
        if fnmatch(path.name, pattern):
            yield path


def link_free_entries(directory: Path) -> dict[tuple[str, ...], int | None] | None:
    """Map every entry below ``directory`` to its byte size, ``None`` unless a regular file.

    Keys are path parts relative to ``directory`` exactly as listed, so a key
    names the entry ``Path.resolve`` reports below the resolved folder.
    Unreadable folders are skipped as ``Path.rglob`` does. The result is ``None``
    when any entry is a symbolic link, a junction, or another Windows reparse
    point that names a different path, because only then can resolution leave
    the listed tree.
    """
    entries: dict[tuple[str, ...], int | None] = {}
    pending: list[tuple[Path, tuple[str, ...]]] = [(directory, ())]
    while pending:
        folder, prefix = pending.pop()
        for entry in _sorted_entries(folder):
            if _redirects(entry):
                return None
            relative = (*prefix, entry.name)
            if entry.is_dir(follow_symlinks=False):
                entries[relative] = None
                pending.append((folder / entry.name, relative))
            elif entry.is_file(follow_symlinks=False):
                entries[relative] = entry.stat(follow_symlinks=False).st_size
            else:
                entries[relative] = None
    return entries


class RunCache:
    """File text, parsed documents, resolved paths and listings for one check run.

    Create one per run and pass it down explicitly. Never keep it between runs:
    a later run must see files changed since. Cached documents are shared, so
    callers must not mutate them. Keys are path strings, so differently spelled
    paths stay distinct exactly as the file system would treat them.
    """

    __slots__ = ("_documents", "_listings", "_resolved", "_texts")

    def __init__(self) -> None:
        """Start empty; every entry is filled on first use."""
        self._texts: dict[str, str] = {}
        self._documents: dict[tuple[str, Callable[[str], object]], object] = {}
        self._resolved: dict[str, Path] = {}
        self._listings: dict[str, list[Path]] = {}

    def read_text(self, path: Path) -> str:
        """Return the UTF-8 text of ``path``, reading the file once per run."""
        key = str(path)
        text = self._texts.get(key)
        if text is None:
            text = path.read_text(encoding="utf-8")
            self._texts[key] = text
        return text

    def document(self, path: Path, decode: Callable[[str], object]) -> object:
        """Return ``decode`` applied to the text of ``path``, decoding it once per run.

        A decoding failure is not cached, so every caller receives it.

        Args:
            path (Path): File to read.
            decode (Callable[[str], object]): Parser for the text.

        Returns:
            object: The shared decoded document; callers must not mutate it.
        """
        key = (str(path), decode)
        if key not in self._documents:
            self._documents[key] = decode(self.read_text(path))
        return self._documents[key]

    def resolve(self, path: Path) -> Path:
        """Return ``path.resolve()``, resolving each path spelling once per run."""
        key = str(path)
        resolved = self._resolved.get(key)
        if resolved is None:
            resolved = path.resolve()
            self._resolved[key] = resolved
        return resolved

    def unlinked_files(self, root: Path, pattern: str) -> list[Path]:
        """Return ``unlinked_files(root, pattern)``, walking ``root`` once per run.

        Args:
            root (Path): Directory to search; nothing matches when it is absent or linked.
            pattern (str): ``fnmatch`` pattern applied to each file name.

        Returns:
            list[Path]: Matching regular files beneath ``root``, in walk order.
        """
        key = str(root)
        listing = self._listings.get(key)
        if listing is None:
            listing = [] if is_link(root) else list(_walk_unlinked(root))
            self._listings[key] = listing
        return [path for path in listing if fnmatch(path.name, pattern)]
