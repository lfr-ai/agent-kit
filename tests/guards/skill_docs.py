"""Shared skill-document readers for repository guard tests."""

from __future__ import annotations

import re
from typing import TYPE_CHECKING, Final

import yaml

if TYPE_CHECKING:
    from pathlib import Path

LINK: Final[re.Pattern[str]] = re.compile(r"\]\(([^)\s#]+)")


def frontmatter(path: Path) -> tuple[dict[str, str], str]:
    """Return a Markdown file's frontmatter values as strings, and its body."""
    _, header, body = path.read_text(encoding="utf-8").split("---\n", 2)
    metadata = yaml.safe_load(header)
    assert isinstance(metadata, dict)
    return {str(key): str(value) for key, value in metadata.items()}, body


def reachable(skill: Path) -> set[Path]:
    """Return every existing file that local Markdown links reach from SKILL.md."""
    pending = [skill / "SKILL.md"]
    seen: set[Path] = set()
    while pending:
        path = pending.pop().resolve()
        if path in seen or not path.is_file():
            continue
        seen.add(path)
        if path.suffix == ".md":
            text = path.read_text(encoding="utf-8")
            pending.extend(
                path.parent / target
                for target in LINK.findall(text)
                if "://" not in target
            )
    return seen
