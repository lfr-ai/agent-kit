"""Require a shebang on every file the git index marks executable.

Upstream ``check-executables-have-shebangs`` selects files by the working-tree
executable bit, so it selects every file on Windows and none on a Linux checkout
without executables. Reading index modes gives the same verdict on every OS.
"""

from collections.abc import Callable, Iterable, Sequence
from pathlib import Path
import shutil
import subprocess
import sys

_EXECUTABLE_MODE = "100755"
_SHEBANG = b"#!"


def executables_without_shebang(
    *, index: str, read_head: Callable[[str], bytes]
) -> list[str]:
    """Return executable index entries whose content does not start with a shebang.

    Args:
        index (str): Output of ``git ls-files -z --stage``.
        read_head (Callable[[str], bytes]): Reads the first bytes of a tracked path.

    Returns:
        list[str]: Offending paths in index order.
    """
    offenders: list[str] = []
    for record in filter(None, index.split("\0")):
        metadata, _, path = record.partition("\t")
        if metadata.split()[0] == _EXECUTABLE_MODE and read_head(path) != _SHEBANG:
            offenders.append(path)
    return offenders


def _read_head(path: str) -> bytes:
    with Path(path).open("rb") as handle:
        return handle.read(len(_SHEBANG))


def _index(paths: Iterable[str]) -> str:
    git = shutil.which("git")
    if git is None:
        msg = "git is required to read index file modes"
        raise FileNotFoundError(msg)
    return subprocess.run(  # noqa: S603 - fixed git arguments, no shell
        [git, "--literal-pathspecs", "ls-files", "-z", "--stage", "--", *paths],
        check=True,
        capture_output=True,
        encoding="utf-8",
        errors="surrogateescape",
    ).stdout


def main(argv: Sequence[str] | None = None) -> int:
    """Report executable files without a shebang; return 1 when any exist."""
    paths = sys.argv[1:] if argv is None else argv
    offenders = executables_without_shebang(index=_index(paths), read_head=_read_head)
    for path in offenders:
        sys.stderr.write(
            f"{path}: executable in git without a shebang; add one or run "
            f"`git add --chmod=-x {path}`.\n"
        )
    return int(bool(offenders))


if __name__ == "__main__":
    raise SystemExit(main())
