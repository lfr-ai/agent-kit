"""Strict coverage JSON input, its stable diagnostic, and asset path safety."""

from __future__ import annotations

from enum import StrEnum, unique
from typing import TYPE_CHECKING

from agent_kit.core.errors import DuplicateJSONFieldError
from agent_kit.core.paths import is_relative_file_path
from agent_kit.infrastructure.documents import load_json
from scripts.checks.filesystem import RunCache

if TYPE_CHECKING:
    from pathlib import Path


@unique
class _CoverageIssue(StrEnum):
    """Stable diagnostics for invalid inventory structure."""

    DUPLICATE_KEY = "duplicate coverage or asset key"


class _CoverageInputError(ValueError):
    """Report a known duplicate-key error from coverage JSON."""

    def __init__(self, issue: _CoverageIssue) -> None:
        """Retain ``issue`` and use its fixed diagnostic as the message."""
        self.issue = issue
        super().__init__(issue.value)


def read_json(path: Path, *, cache: RunCache | None = None) -> object:
    """Read JSON at ``path``; a repeated key raises ``_CoverageInputError``.

    Args:
        path (Path): JSON document to decode.
        cache (RunCache | None): Run cache that decodes ``path`` once; ``None`` reads afresh.

    Returns:
        object: The decoded document; shared with other readers when ``cache`` is given.

    Raises:
        _CoverageInputError: If the document repeats a key.
    """
    try:
        return (cache or RunCache()).document(path, load_json)
    except DuplicateJSONFieldError as error:
        raise _CoverageInputError(_CoverageIssue.DUPLICATE_KEY) from error


def unsafe_asset(
    root: Path, relative: object, *, cache: RunCache | None = None
) -> bool:
    """Reject non-string, absolute, drive, backslash, parent, missing, or escaping paths.

    Args:
        root (Path): Repository root the asset must stay inside.
        relative (object): Decoded asset reference.
        cache (RunCache | None): Run cache that resolves each path once; ``None`` resolves afresh.

    Returns:
        bool: ``True`` when the reference must be rejected.
    """
    paths = cache or RunCache()
    return (
        not isinstance(relative, str)
        or not is_relative_file_path(relative)
        or not (root / relative).is_file()
        or not paths.resolve(root / relative).is_relative_to(paths.resolve(root))
    )
