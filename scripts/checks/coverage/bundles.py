"""Authored bundle identities and the replacement recorded for each original."""

from __future__ import annotations

import ast
from dataclasses import dataclass
from typing import TYPE_CHECKING

import yaml

from agent_kit.core.guards import is_json_object
from agent_kit.infrastructure.documents import decode_frontmatter
from scripts.checks.coverage.inputs import read_json, unsafe_asset
from scripts.checks.filesystem import RunCache, is_link

if TYPE_CHECKING:
    from collections.abc import Collection
    from pathlib import Path

_SCRIPT_DISPOSITIONS = {
    "superseded-by-apm-owned-drift",
    "consumer-owned",
    "operator-owned",
    "excluded-copier",
}


@dataclass(frozen=True, kw_only=True, slots=True)
class _Bundles:
    """Capability identities discovered in every authored bundle."""

    skills: dict[str, Path]
    instructions: set[str]
    roles: set[str]
    prompts: set[str]


def _collect_skills(
    root: Path, bundle: Path, skills: dict[str, Path], cache: RunCache
) -> list[str]:
    """Record each bundle skill identity and report unreadable metadata.

    Args:
        root (Path): Repository root used to relativize failure paths.
        bundle (Path): Authored bundle directory to scan.
        skills (dict[str, Path]): Collector mapping skill name to its ``SKILL.md``.
        cache (RunCache): Run cache that walks and reads each file once.

    Returns:
        list[str]: One failure per skill whose metadata is unreadable or unnamed,
        and one per name that an earlier skill already claimed.
    """
    failures: list[str] = []
    for path in cache.unlinked_files(bundle, "SKILL.md"):
        metadata, error = decode_frontmatter(cache.read_text(path))
        if error or metadata is None:
            failures.append(f"{path.relative_to(root)}: invalid skill metadata")
            continue
        name = metadata.get("name") if is_json_object(metadata) else None
        if not isinstance(name, str):
            failures.append(f"{path.relative_to(root)}: missing skill identity")
            continue
        if name in skills:
            failures.append(f"duplicate skill {name}")
            continue
        skills[name] = path
    return failures


def _collect_roles(
    root: Path, bundle: Path, roles: set[str], cache: RunCache
) -> list[str]:
    """Record native role identities and report invalid or duplicate roles.

    Args:
        root (Path): Repository root used to relativize failure paths.
        bundle (Path): Authored bundle directory to scan.
        roles (set[str]): Collector of role identifiers seen so far.
        cache (RunCache): Run cache that walks and decodes each file once.

    Returns:
        list[str]: One failure per invalid role asset or duplicate role.
    """
    failures: list[str] = []
    for path in cache.unlinked_files(bundle, "agents.json"):
        asset = read_json(path, cache=cache)
        entries = asset.get("roles") if is_json_object(asset) else None
        if not isinstance(entries, list):
            failures.append(f"{path.relative_to(root)}: invalid native role asset")
            continue
        for role in entries:
            identifier = role.get("id") if is_json_object(role) else None
            if not isinstance(identifier, str):
                continue
            if identifier in roles:
                failures.append(f"duplicate role {identifier}")
            roles.add(identifier)
    return failures


def _parse_template(path: Path, cache: RunCache) -> None:
    """Parse a source template with the parser for its rendered suffix.

    Decoded JSON and YAML stay in ``cache`` for later checks of the same template.

    Args:
        path (Path): Template to parse.
        cache (RunCache): Run cache that reads and decodes each template once.
    """
    name = path.name.removesuffix(".template")
    if name.endswith(".json"):
        read_json(path, cache=cache)
    elif name.endswith((".yaml", ".yml")):
        cache.document(path, yaml.safe_load)
    elif name.endswith(".py"):
        ast.parse(cache.read_text(path))


def _template_failures(root: Path, bundle: Path, cache: RunCache) -> list[str]:
    """Report source templates whose rendered syntax cannot be parsed.

    Args:
        root (Path): Repository root used to relativize failure paths.
        bundle (Path): Authored bundle directory to scan.
        cache (RunCache): Run cache that walks, reads and decodes each file once.

    Returns:
        list[str]: One failure per template with invalid syntax.
    """
    failures: list[str] = []
    for path in cache.unlinked_files(bundle, "*.template"):
        try:
            _parse_template(path, cache)
        except (ValueError, SyntaxError, yaml.YAMLError):
            failures.append(f"{path.relative_to(root)}: invalid source template syntax")
    return failures


def scan_bundles(
    root: Path, *, cache: RunCache | None = None
) -> tuple[_Bundles, list[str]]:
    """Collect capability identities from the root and every package bundle.

    Linked bundles, folders and files are skipped so a link cannot import
    capabilities from outside the repository.

    Args:
        root (Path): Repository root whose bundles are scanned.
        cache (RunCache | None): Run cache that walks, reads and decodes each file
            once; ``None`` uses a cache for this scan only.

    Returns:
        tuple[_Bundles, list[str]]: The identities, and the metadata, role and
        template failures found while scanning.
    """
    cache = cache or RunCache()
    bundles = _Bundles(skills={}, instructions=set(), roles=set(), prompts=set())
    failures: list[str] = []
    packages = root / "packages"
    candidates = [root / ".apm"]
    if not is_link(packages):
        candidates.extend(
            sorted(path for path in packages.glob("*/.apm") if not is_link(path.parent))
        )
    for bundle in candidates:
        if is_link(bundle) or not bundle.is_dir():
            continue
        failures.extend(_collect_skills(root, bundle, bundles.skills, cache))
        bundles.instructions.update(
            path.name.removesuffix(".instructions.md")
            for path in cache.unlinked_files(bundle, "*.instructions.md")
        )
        prompts = bundle / "prompts"
        if not is_link(prompts):
            bundles.prompts.update(
                path.name.removesuffix(".prompt.md")
                for path in prompts.glob("*.prompt.md")
                if path.is_file() and not is_link(path)
            )
        failures.extend(_collect_roles(root, bundle, bundles.roles, cache))
        failures.extend(_template_failures(root, bundle, cache))
    return bundles, failures


def _unresolved(
    section: dict[str, object], known: Collection[str], label: str
) -> list[str]:
    """Report entries whose recorded replacement is not a known identity.

    Args:
        section (dict[str, object]): Original identity mapped to its decoded replacement.
        known (Collection[str]): Replacement identities that exist in the bundles.
        label (str): Replacement kind named in each failure message.

    Returns:
        list[str]: One failure per entry whose replacement is not a known string.
    """
    return [
        f"missing {label} replacement {name}: {target}"
        for name, target in section.items()
        if not isinstance(target, str) or target not in known
    ]


def _skill_replacement_failures(
    skills: dict[str, object], exclusions: dict[str, object], available: set[str]
) -> list[str]:
    """Require a replacement or an exclusion rationale for every skill.

    Args:
        skills (dict[str, object]): Original skill mapped to its replacement, or ``None``.
        exclusions (dict[str, object]): Excluded skill mapped to its rationale.
        available (set[str]): Skill names that exist in the bundles.

    Returns:
        list[str]: One failure per skill with neither a replacement nor a rationale.
    """
    failures: list[str] = []
    for name, target in skills.items():
        if target is None:
            if not exclusions.get(name):
                failures.append(f"missing rationale for excluded {name}")
        elif not isinstance(target, str) or target not in available:
            failures.append(f"missing skill replacement {name}: {target}")
    return failures


def _prompt_file_failures(
    prompt_files: object, commands: dict[str, object], prompts: set[str]
) -> list[str]:
    """Require native prompt replacements for recorded original commands.

    Args:
        prompt_files (object): Decoded ``prompt_files`` value.
        commands (dict[str, object]): Recorded original commands.
        prompts (set[str]): Native prompt names that exist in the bundles.

    Returns:
        list[str]: One failure per mapping that is unknown or has no native prompt.
    """
    if not is_json_object(prompt_files):
        return ["prompt_files must map original commands to prompts"]
    failures: list[str] = []
    for name, target in prompt_files.items():
        if name not in commands:
            failures.append(f"prompt file mapping names no original command: {name}")
        elif not isinstance(target, str) or target not in prompts:
            failures.append(f"missing native prompt replacement {name}: {target}")
    return failures


def _script_failures(
    root: Path, scripts: dict[str, object], cache: RunCache
) -> list[str]:
    """Require a known disposition or a safe Python replacement per script.

    Args:
        root (Path): Repository root the replacement scripts must stay inside.
        scripts (dict[str, object]): Original script mapped to its decoded disposition.
        cache (RunCache): Run cache that resolves each path once.

    Returns:
        list[str]: One failure per script with an unknown or unsafe disposition.
    """
    return [
        f"missing or unsafe script disposition {name}: {target}"
        for name, target in scripts.items()
        if not (isinstance(target, str) and target in _SCRIPT_DISPOSITIONS)
        and (
            unsafe_asset(root, target, cache=cache)
            or not isinstance(target, str)
            or not target.endswith(".py")
        )
    ]


def replacement_failures(
    root: Path,
    sections: dict[str, dict[str, object]],
    *,
    exclusions: dict[str, object],
    prompt_files: object,
    bundles: _Bundles,
    cache: RunCache | None = None,
) -> list[str]:
    """Check every recorded replacement against the discovered bundles.

    Args:
        root (Path): Repository root passed through to script checks.
        sections (dict[str, dict[str, object]]): Validated baseline sections.
        exclusions (dict[str, object]): Excluded skill mapped to its rationale.
        prompt_files (object): Decoded ``prompt_files`` value.
        bundles (_Bundles): Identities discovered in every authored bundle.
        cache (RunCache | None): Run cache that resolves each path once; ``None``
            resolves afresh.

    Returns:
        list[str]: One failure per missing replacement across all sections.
    """
    failures = _skill_replacement_failures(
        sections["skills"], exclusions, set(bundles.skills)
    )
    failures.extend(
        _unresolved(sections["instructions"], bundles.instructions, "instruction")
    )
    failures.extend(
        _unresolved(sections["prompts"], bundles.skills, "command procedure")
    )
    failures.extend(
        _prompt_file_failures(prompt_files, sections["prompts"], bundles.prompts)
    )
    failures.extend(_unresolved(sections["agents"], bundles.roles, "native role"))
    failures.extend(_script_failures(root, sections["scripts"], cache or RunCache()))
    return failures
