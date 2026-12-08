"""Check authored skill resource depth without executing consumer resources."""

import argparse
import ast
from dataclasses import dataclass
import json
from pathlib import Path
import sys
from typing import TypedDict
from urllib.parse import unquote, urlsplit

from agent_kit.core.text import markdown_link_targets
from scripts.checks.filesystem import RunCache, is_link, link_free_entries
from scripts.checks.markdown import local_link_targets

_ROOT = Path(__file__).resolve().parent.parent.parent


def _skills(root: Path) -> list[Path]:
    """Find canonical skills, never generated runtime copies."""
    return sorted(
        [
            *(root / ".apm/skills").glob("*/SKILL.md"),
            *(root / "packages").glob("*/.apm/skills/*/SKILL.md"),
        ]
    )


def _files(directory: Path) -> list[Path]:
    """List authored resources without counting bytecode as capability content."""
    return sorted(
        path
        for path in directory.rglob("*")
        if path.is_file() and "__pycache__" not in path.parts
    )


class SkillResources(TypedDict):
    """One canonical skill's authored resource paths, without validation."""

    skill: str
    path: str
    references: list[str]
    assets: list[str]
    scripts: list[str]


def inventory(root: Path) -> list[SkillResources]:
    """List authored resources for canonical skills under ``root``.

    Generated runtime copies and files under ``__pycache__`` are not counted.
    This census does not validate resource containment or discoverability; use
    ``check`` for those checks.

    Records are sorted by canonical ``SKILL.md`` path; the list is empty if no
    canonical skills exist. ``skill`` is the directory name, ``path`` the
    root-relative POSIX path to ``SKILL.md``, and ``references``, ``assets`` and
    ``scripts`` hold sorted skill-relative POSIX file paths, empty when absent.
    References and assets include all files in their respective directories;
    scripts include every ``.py`` file anywhere in the skill, so these lists can
    overlap.
    """
    records: list[SkillResources] = []
    for skill in _skills(root):
        home = skill.parent
        resources = _files(home)
        records.append(
            {
                "skill": home.name,
                "path": skill.relative_to(root).as_posix(),
                "references": [
                    path.relative_to(home).as_posix()
                    for path in resources
                    if path.is_relative_to(home / "references")
                ],
                "assets": [
                    path.relative_to(home).as_posix()
                    for path in resources
                    if path.is_relative_to(home / "assets")
                ],
                "scripts": [
                    path.relative_to(home).as_posix()
                    for path in resources
                    if path.suffix == ".py"
                ],
            }
        )
    return records


@dataclass(frozen=True, kw_only=True, slots=True)
class _SkillTree:
    """One skill folder listed once per run, resolving paths below it from the listing.

    Attributes:
        home (Path): Skill directory as discovered below the repository root.
        boundary (Path): Resolved ``home`` that linked files must stay inside.
        entries (dict[tuple[str, ...], int | None] | None): The result of
            ``link_free_entries(home)``; ``None`` when ``home`` or any entry below
            it may redirect, so every path is then resolved by the file system.
    """

    home: Path
    boundary: Path
    entries: dict[tuple[str, ...], int | None] | None

    def listed(self, path: Path) -> tuple[str, ...] | None:
        """Return the listed entry key that ``path`` names, or ``None`` when unsure.

        ``path`` must start with the exact ``home`` or ``boundary`` parts. Below a
        link-free folder ``Path.resolve`` applies ``..`` lexically, so it is applied
        here too. A path that climbs above the skill or does not name a listed
        entry exactly returns ``None``, leaving resolution, case and platform name
        rules to the file system.
        """
        if self.entries is None:
            return None
        for base in (self.home, self.boundary):
            relative = _below(path.parts, base.parts)
            if relative is not None and relative in self.entries:
                return relative
        return None

    def real(self, path: Path, cache: RunCache) -> Path:
        """Return ``path.resolve()``, from the listing when ``path`` names a listed entry.

        Args:
            path (Path): Path to resolve, possibly with ``..`` parts.
            cache (RunCache): Run cache that resolves unlisted paths once.

        Returns:
            Path: The resolved path.
        """
        relative = self.listed(path)
        return (
            cache.resolve(path)
            if relative is None
            else self.boundary.joinpath(*relative)
        )

    def source(self, path: Path) -> Path:
        """Return the ``home`` spelling of a listed entry, so each file is read once."""
        relative = self.listed(path)
        return path if relative is None else self.home.joinpath(*relative)

    def is_file(self, path: Path) -> bool:
        """Return ``path.is_file()``, from the listing when ``path`` names a listed entry."""
        relative = self.listed(path)
        if relative is None or self.entries is None:
            return path.is_file()
        return self.entries[relative] is not None

    def size(self, path: Path) -> int:
        """Return ``path.stat().st_size``, from the listing for a listed regular file."""
        relative = self.listed(path)
        size = (
            None if relative is None or self.entries is None else self.entries[relative]
        )
        return path.stat().st_size if size is None else size

    def files(self) -> list[Path]:
        """Return ``_files(home)``, built from the listing when one exists."""
        if self.entries is None:
            return _files(self.home)
        return sorted(
            path
            for path in (
                self.home.joinpath(*relative)
                for relative, size in self.entries.items()
                if size is not None
            )
            if "__pycache__" not in path.parts
        )


def _below(parts: tuple[str, ...], base: tuple[str, ...]) -> tuple[str, ...] | None:
    """Return ``parts`` below ``base`` with ``..`` applied; ``None`` outside ``base``.

    Args:
        parts (tuple[str, ...]): Parts of the path to place.
        base (tuple[str, ...]): Parts of the folder the path must start with exactly.

    Returns:
        tuple[str, ...] | None: The remaining parts, or ``None`` when ``parts`` does
        not start below ``base`` or climbs back out of it.
    """
    if len(parts) <= len(base) or parts[: len(base)] != base:
        return None
    collapsed: list[str] = []
    for part in parts[len(base) :]:
        if part != "..":
            collapsed.append(part)
        elif collapsed:
            collapsed.pop()
        else:
            return None
    return tuple(collapsed)


def _scan(home: Path, cache: RunCache) -> _SkillTree:
    """List one skill folder for this run; a linked ``home`` is never listed."""
    entries = None if is_link(home) else link_free_entries(home)
    return _SkillTree(home=home, boundary=cache.resolve(home), entries=entries)


def _reachable(
    skill: Path, *, tree: _SkillTree | None = None, cache: RunCache | None = None
) -> set[Path]:
    """Follow local resource links transitively inside this skill's boundary.

    Args:
        skill (Path): The skill's ``SKILL.md``.
        tree (_SkillTree | None): Listing of the skill folder; ``None`` lists it now.
        cache (RunCache | None): Run cache that reads and resolves each path once;
            ``None`` uses a cache for this call only.

    Returns:
        set[Path]: Resolved files reached from ``skill``, including ``skill``.
    """
    cache = cache or RunCache()
    tree = tree or _scan(skill.parent, cache)
    pending = [tree.real(skill, cache)]
    visited: set[Path] = set()
    while pending:
        path = pending.pop()
        if path in visited:
            continue
        visited.add(path)
        if path.suffix == ".md":
            pending.extend(_linked_files(path, tree, cache))
    return visited


def _linked_files(path: Path, tree: _SkillTree, cache: RunCache) -> list[Path]:
    """Return local files linked from one document that stay inside the skill.

    Args:
        path (Path): Resolved Markdown document to read.
        tree (_SkillTree): Listing of the skill whose boundary linked files must stay inside.
        cache (RunCache): Run cache that reads and resolves each path once.

    Returns:
        list[Path]: Resolved existing files, in link order.
    """
    linked: list[Path] = []
    for target in local_link_targets(cache.read_text(tree.source(path))):
        resolved = tree.real(path.parent / target, cache)
        if resolved.is_relative_to(tree.boundary) and tree.is_file(resolved):
            linked.append(resolved)
    return linked


def _python_failures(resources: list[Path], root: Path, cache: RunCache) -> list[str]:
    """Parse executable resources without importing or running them.

    Args:
        resources (list[Path]): Skill resource files to inspect.
        root (Path): Repository root used to relativize failure paths.
        cache (RunCache): Run cache that reads each file once.

    Returns:
        list[str]: One failure per Python resource with a syntax error.
    """
    failures: list[str] = []
    for path in resources:
        if path.suffix == ".py":
            try:
                ast.parse(cache.read_text(path), filename=str(path))
            except SyntaxError:
                failures.append(f"{path.relative_to(root)}: invalid Python syntax")
    return failures


def check(root: Path, *, cache: RunCache | None = None) -> list[str]:
    """Return failures for checklist-only, undiscoverable, escaping or invalid resources.

    Args:
        root (Path): Repository root whose canonical skills are checked.
        cache (RunCache | None): Run cache shared with other checks of the same run;
            ``None`` uses a cache for this call only.

    Returns:
        list[str]: One failure per unsafe, undiscoverable, escaping or invalid resource.
    """
    cache = cache or RunCache()
    failures: list[str] = []
    skills = _skills(root)
    if not skills:
        return ["no canonical skills found"]
    for skill in skills:
        tree = _scan(skill.parent, cache)
        if not _contained(root, tree, cache):
            failures.append(f"{tree.home.name}: unsafe resource path")
            continue
        resources = tree.files()
        reached = _reachable(skill, tree=tree, cache=cache)
        failures.extend(_discoverability_failures(tree, resources, reached, cache))
        failures.extend(_escaping_link_failures(tree, resources, cache))
        failures.extend(_python_failures(resources, root, cache))
    return failures


def _escaping_link_failures(
    tree: _SkillTree, resources: list[Path], cache: RunCache
) -> list[str]:
    """Reject local Markdown links that leave a skill, which installs on its own.

    Args:
        tree (_SkillTree): Listing of the skill directory.
        resources (list[Path]): Authored files in the skill.
        cache (RunCache): Run cache that reads and resolves each path once.

    Returns:
        list[str]: One failure per local link that resolves outside the skill.
    """
    home = tree.home
    failures: list[str] = []
    for path in resources:
        if path.suffix != ".md":
            continue
        for target in markdown_link_targets(cache.read_text(path)):
            parts = urlsplit(target)
            if parts.scheme or parts.netloc or not parts.path:
                continue
            resolved = tree.real(path.parent / unquote(parts.path), cache)
            if not resolved.is_relative_to(tree.boundary):
                document = path.relative_to(home).as_posix()
                failures.append(
                    f"{home.name}: {document} links outside the skill: {target}"
                )
    return failures


def _contained(root: Path, tree: _SkillTree, cache: RunCache) -> bool:
    """Return whether a skill and every entry stay real and inside their roots.

    A listed tree has no link or redirecting entry, so each entry resolves below
    the resolved skill folder; any other tree is checked entry by entry.

    Args:
        root (Path): Repository root the skill must stay inside.
        tree (_SkillTree): Listing of the skill directory.
        cache (RunCache): Run cache that resolves each path once.

    Returns:
        bool: ``True`` when no entry is linked or escapes its root.
    """
    if not tree.boundary.is_relative_to(cache.resolve(root)):
        return False
    if tree.entries is not None:
        return True
    return not any(
        path.is_symlink()
        or path.is_junction()
        or not cache.resolve(path).is_relative_to(tree.boundary)
        for path in [tree.home, *tree.home.rglob("*")]
    )


def _discoverability_failures(
    tree: _SkillTree, resources: list[Path], reached: set[Path], cache: RunCache
) -> list[str]:
    """Require a nonempty, linked reference and asset for one skill.

    Args:
        tree (_SkillTree): Listing of the skill directory.
        resources (list[Path]): Authored files in the skill.
        reached (set[Path]): Resolved files reachable from ``SKILL.md``.
        cache (RunCache): Run cache that resolves each path once.

    Returns:
        list[str]: One failure per missing or unreachable category.
    """
    home = tree.home
    failures: list[str] = []
    for category, label in (("references", "reference"), ("assets", "asset")):
        candidates = [
            path
            for path in resources
            if path.is_relative_to(home / category)
            and tree.size(path)
            and (category != "references" or path.suffix == ".md")
        ]
        if not candidates:
            failures.append(f"{home.name}: missing nonempty {label}")
        elif not any(tree.real(path, cache) in reached for path in candidates):
            failures.append(f"{home.name}: no reachable {label} from SKILL.md")
    return failures


def main() -> int:
    """Print resource inventory and explicit failures without changing source."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=_ROOT)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    try:
        failures = check(args.root)
        records = inventory(args.root)
    except (OSError, UnicodeError, ValueError) as error:
        sys.stderr.write(f"Resource inputs cannot be read: {error}\n")
        return 1
    if args.json:
        sys.stdout.write(
            f"{json.dumps({'valid': not failures, 'failures': failures, 'skills': records})}\n"
        )
    else:
        for failure in failures:
            sys.stderr.write(f"{failure}\n")
        if not failures:
            sys.stdout.write(
                f"Linked references, assets and Python syntax passed for {len(records)} skills.\n"
            )
    return int(bool(failures))


if __name__ == "__main__":
    raise SystemExit(main())
