"""Repository tree walks that never cross symbolic links or Windows junctions."""

from collections.abc import Iterator
from fnmatch import fnmatch
from pathlib import Path


def is_link(path: Path) -> bool:
    """Return whether ``path`` is a symbolic link or a Windows junction.

    ``Path.is_symlink`` is false for junctions, and ``os.walk`` and ``Path.rglob``
    descend into them, so both checks are needed before following an entry.
    """
    return path.is_symlink() or path.is_junction()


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
    for directory, directories, files in root.walk():
        directories[:] = sorted(
            name for name in directories if not is_link(directory / name)
        )
        for name in sorted(files):
            path = directory / name
            if fnmatch(name, pattern) and path.is_file() and not is_link(path):
                yield path
