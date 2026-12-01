"""Catalog-generated APM profile manifest and ownership contracts."""

import json
from pathlib import Path
import re
import sys
from unittest.mock import patch

import pytest
from scripts.build_profiles import ProfileBuildError, check, main, write
import yaml

from agent_kit.application.catalog import CompositionCollisionError, CompositionError
from agent_kit.application.catalog import service as catalog_service
from agent_kit.infrastructure.catalog import FileCatalogAdapter
from scripts import build_profiles

_NATIVE_REFERENCES = [
    {
        "git": "https://github.com/lfr-ai/agent-kit.git",
        "path": f"profiles/native/{runtime}",
        "ref": "v0.1.0",
        "targets": [runtime],
    }
    for runtime in ("copilot", "claude")
]


def test_profiles_are_compact_meta_packages_for_the_catalog_closure(
    source_root: Path,
) -> None:
    catalog_path = source_root / "catalog.json"
    catalog = json.loads(catalog_path.read_text(encoding="utf-8"))
    catalog["profiles"]["starter-backend"] = {
        "extends": ["backend"],
        "bundles": [],
    }
    catalog_path.write_text(json.dumps(catalog), encoding="utf-8")
    for bundle, name, url in (
        ("shared", "context7", "https://mcp.context7.com/mcp/oauth"),
        ("backend", "postman", "https://mcp.postman.com/minimal"),
    ):
        package_manifest = source_root / f"packages/{bundle}/apm.yml"
        manifest_data = json.loads(package_manifest.read_text(encoding="utf-8"))
        manifest_data["dependencies"]["mcp"] = [
            {
                "name": name,
                "registry": False,
                "transport": "http",
                "url": url,
            }
        ]
        package_manifest.write_text(json.dumps(manifest_data), encoding="utf-8")

    write(source_root)

    assert check(source_root) == []
    assert not (source_root / "profiles/toolkit").exists()
    assert (source_root / "profiles/starters/backend/apm.yml").is_file()
    assert not (source_root / "profiles/starter-backend").exists()
    manifest_path = source_root / "profiles/backend/apm.yml"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert manifest["name"] == "agent-kit-profile-backend"
    assert manifest["version"] == "0.1.0"
    assert manifest["targets"] == ["copilot", "claude"]
    assert manifest["includes"] == []
    assert manifest["dependencies"]["apm"] == [
        "lfr-ai/agent-kit/packages/shared#v0.1.0",
        "lfr-ai/agent-kit/packages/backend#v0.1.0",
        *_NATIVE_REFERENCES,
    ]
    assert {server["name"] for server in manifest["dependencies"]["mcp"]} == {
        "context7",
        "postman",
    }
    assert not (source_root / "profiles/backend/.apm").exists()
    assert (source_root / ".agents/agentic-setup/profile-lock.json").is_file()


def test_profile_generation_refuses_unowned_files(source_root: Path) -> None:
    owned = source_root / "profiles/backend"
    owned.mkdir(parents=True)
    marker = owned / "operator-owned.txt"
    marker.write_text("keep", encoding="utf-8")

    with pytest.raises(ProfileBuildError, match="unowned files"):
        write(source_root)

    assert marker.read_text(encoding="utf-8") == "keep"


def test_profile_planning_validates_once_but_renders_every_profile(
    source_root: Path,
) -> None:
    with (
        patch.object(
            catalog_service, "parse_catalog", wraps=catalog_service.parse_catalog
        ) as parse,
        patch.object(
            catalog_service,
            "render_native_agents",
            wraps=catalog_service.render_native_agents,
        ) as render,
    ):
        planned = build_profiles._planned_profiles(source_root)

    assert "profiles/fullstack/apm.yml" in planned
    parse.assert_called_once()
    catalog = json.loads((source_root / "catalog.json").read_bytes())
    assert render.call_count == len(catalog["profiles"])


@pytest.mark.parametrize(
    "relative",
    ["instructions/KIT-SHARED.instructions.md", "Selection.JSON"],
)
def test_unpublished_profile_still_checks_composition_destinations(
    source_root: Path, relative: str
) -> None:
    """Even a project-only profile must be composable before publishing anything."""
    manifest_path = source_root / "apm.yml"
    manifest = json.loads(manifest_path.read_bytes())
    if relative == "Selection.JSON":
        manifest["includes"].append(f".apm/{relative}")
        manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
        content = b"{}"
    else:
        content = (
            source_root / ".apm/instructions/kit-toolkit.instructions.md"
        ).read_bytes()
    (source_root / ".apm" / relative).write_bytes(content)

    with pytest.raises(CompositionCollisionError, match="case-insensitive"):
        write(source_root)

    assert not (source_root / "profiles").exists()


def test_unpublished_profile_still_rejects_conflicting_mcp(source_root: Path) -> None:
    for package, url in (
        (".", "https://one.test"),
        ("packages/shared", "https://two.test"),
    ):
        path = source_root / package / "apm.yml"
        manifest = json.loads(path.read_bytes())
        manifest["dependencies"]["mcp"] = [
            {"name": "postman", "registry": False, "transport": "http", "url": url}
        ]
        path.write_text(json.dumps(manifest), encoding="utf-8")

    with pytest.raises(CompositionError, match="one MCP server differently"):
        write(source_root)

    assert not (source_root / "profiles").exists()


def test_profile_generation_preserves_composition_encoding_failure(
    source_root: Path,
) -> None:
    """Escaped JSON can parse even when the composed manifest cannot encode it."""
    path = source_root / "packages/backend/apm.yml"
    manifest = json.loads(path.read_bytes())
    manifest["dependencies"]["mcp"] = [
        {
            "name": "postman",
            "registry": False,
            "transport": "http",
            "url": "https://example.test/\ud800",
        }
    ]
    path.write_text(json.dumps(manifest), encoding="utf-8")
    snapshot = FileCatalogAdapter().load(source_root)

    with pytest.raises(UnicodeEncodeError) as single:
        catalog_service.CatalogService().compose(snapshot, "backend", (), ())
    with pytest.raises(UnicodeEncodeError) as batch:
        write(source_root)

    assert batch.value.args == single.value.args
    assert not (source_root / "profiles").exists()
    assert not (source_root / ".agents/agentic-setup/profile-lock.json").exists()


def test_profile_generation_rejects_duplicate_bundle_declarations(
    source_root: Path,
) -> None:
    path = source_root / "catalog.json"
    catalog = json.loads(path.read_bytes())
    catalog["profiles"]["backend"]["bundles"].append("backend")
    path.write_text(json.dumps(catalog), encoding="utf-8")

    with pytest.raises(ProfileBuildError, match="catalog source validation failed"):
        write(source_root)

    assert not (source_root / "profiles").exists()


def test_profile_generation_refuses_independent_edits(source_root: Path) -> None:
    write(source_root)
    generated = source_root / "profiles/backend/apm.yml"
    generated.write_text("independent edit", encoding="utf-8")

    with pytest.raises(ProfileBuildError, match="edited independently"):
        write(source_root)

    assert generated.read_text(encoding="utf-8") == "independent edit"


def test_profile_generation_recovers_already_published_canonical_output(
    source_root: Path,
) -> None:
    write(source_root)
    manifest_path = source_root / "packages/backend/apm.yml"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["dependencies"]["mcp"] = [
        {
            "name": "postman",
            "registry": False,
            "transport": "http",
            "url": "https://mcp.postman.com/minimal",
        }
    ]
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    planned = build_profiles._planned_profiles(source_root)
    generated = source_root / "profiles/backend/apm.yml"
    generated.write_bytes(planned["profiles/backend/apm.yml"])

    write(source_root)

    assert check(source_root) == []


def test_profile_ledger_with_a_repeated_entry_is_invalid(tmp_path: Path) -> None:
    """A repeated path would let its last hash hide an earlier attestation."""
    digest_a, digest_b = "a" * 64, "b" * 64
    ledger = tmp_path / ".agents/agentic-setup/profile-lock.json"
    ledger.parent.mkdir(parents=True)
    ledger.write_text(
        '{"schema_version": 1, "files": {'
        f'"profiles/x/apm.yml": "{digest_a}", "profiles/x/apm.yml": "{digest_b}"'
        "}}",
        encoding="utf-8",
    )

    with pytest.raises(
        ProfileBuildError, match=r"ledger is unreadable: .*profile-lock"
    ):
        write(tmp_path)


def test_profile_cli_rejects_linked_root_before_resolving(
    source_root: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    linked_root = tmp_path / "linked-root"
    original_is_symlink = Path.is_symlink
    original_resolve = Path.resolve

    def is_symlink(path: Path) -> bool:
        return path == linked_root or original_is_symlink(path)

    def resolve(path: Path, *, strict: bool = False) -> Path:
        if path == linked_root:
            return source_root
        return original_resolve(path, strict=strict)

    monkeypatch.setattr(Path, "is_symlink", is_symlink)
    monkeypatch.setattr(Path, "resolve", resolve)
    monkeypatch.setattr(
        sys,
        "argv",
        ["build_profiles.py", "--root", str(linked_root), "--write"],
    )

    assert main() == 1
    assert not (source_root / "profiles").exists()
    assert not (source_root / ".agents/agentic-setup/profile-lock.json").exists()


def test_profile_generation_tracks_catalog_selection_changes(source_root: Path) -> None:
    write(source_root)
    catalog_path = source_root / "catalog.json"
    catalog = json.loads(catalog_path.read_text(encoding="utf-8"))
    catalog["profiles"]["backend"]["extends"] = []
    catalog_path.write_text(json.dumps(catalog), encoding="utf-8")

    write(source_root)

    generated = json.loads(
        (source_root / "profiles/backend/apm.yml").read_text(encoding="utf-8")
    )
    assert generated["dependencies"]["apm"] == [
        "lfr-ai/agent-kit/packages/backend#v0.1.0",
        *_NATIVE_REFERENCES,
    ]
    assert check(source_root) == []


def test_package_index_lists_each_bundle_with_its_manifest_description() -> None:
    """The packages README indexes every package and each bundle's description."""
    packages = Path(__file__).resolve().parents[3] / "packages"
    index = (packages / "README.md").read_text(encoding="utf-8")
    rows = dict(
        re.findall(
            r"^\| \[`([\w-]+)`\]\(\1/apm\.yml\) \| (.+?) \|$", index, re.MULTILINE
        )
    )
    manifests = {
        path.parent.name: yaml.safe_load(path.read_text(encoding="utf-8"))[
            "description"
        ]
        for path in packages.glob("*/apm.yml")
    }

    assert rows == manifests
    others = re.findall(r"^\| \[`([\w-]+)`\]\(\1/README\.md\) \|", index, re.MULTILINE)
    directories = {path.name for path in packages.iterdir() if path.is_dir()}
    assert sorted([*rows, *others]) == sorted(directories)
    assert all((packages / name / "README.md").is_file() for name in others)
