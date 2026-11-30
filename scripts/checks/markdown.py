"""Local Markdown link targets shared by the documentation and resource checks."""

from collections.abc import Iterator
from urllib.parse import unquote

from agent_kit.core.text import markdown_link_targets

_REMOTE_PREFIXES = ("https://", "http://", "mailto:", "#")


def local_link_targets(text: str) -> Iterator[str]:
    """Yield percent-decoded local link paths without fragments, skipping web, mail, and anchor links."""
    for target in markdown_link_targets(text):
        if not target.startswith(_REMOTE_PREFIXES):
            yield unquote(target.partition("#")[0])
