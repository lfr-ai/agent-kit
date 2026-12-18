"""Focused behavioral and negative tests for catalog validation helpers and compose errors."""

from __future__ import annotations

import copy
from dataclasses import replace
import json
import shutil
from typing import TYPE_CHECKING

import pytest

from agent_kit.application.catalog import CatalogService
from agent_kit.application.catalog.documents import body_text, skill_records
from agent_kit.application.catalog.links import (
    check_hidden_unicode,
    check_links,
    contains_hidden_unicode,
    link_index,
    link_target,
)
from agent_kit.application.catalog.manifest import included_paths
from agent_kit.application.catalog.policy import POLICY, policy_mapping, same_value
from agent_kit.application.catalog.repository import (
    check_bundle_source,
    check_root_documentation,
    check_source_unicode,
)
from agent_kit.application.catalog.schema import (
    check_profile_cycles,
    check_references,
    contained_catalog_path,
    effective_bundles,
    exact_mapping,
    parse_bundles,
    parse_profiles,
    string_list,
)
from agent_kit.application.provenance import ProvenanceService
from agent_kit.core.models import (
    Bundle,
    BundleKind,
    BundleSource,
    Catalog,
    CatalogSnapshot,
    Finding,
    Profile,
    SourceDocument,
)
from agent_kit.infrastructure.catalog import FileCatalogAdapter
from agent_kit.infrastructure.output import OutputAdapter

if TYPE_CHECKING:
    from pathlib import Path


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("", None),
        (".", "."),
        ("packages/backend", "packages/backend"),
        ("..", None),
        ("C:/drive", None),
        ("nested\\windows.md", None),
        ("./packages/backend", None),
        ("packages/backend/", None),
        ("packages//backend", None),
        ("packages/./backend", None),
        ("./", None),
        ("packages/aux", None),
        ("packages/foo:bar", None),
    ],
)
def test_contained_catalog_path_accepts_normal_and_rejects_unsafe(
    value: str, expected: str | None
) -> None:
    """Containment validation accepts normalized relative paths and rejects unsafe ones."""
    assert contained_catalog_path(value) == expected


@pytest.mark.parametrize("root_name", ["skills", "instructions", "prompts"])
def test_resource_roots_must_be_directories(source_root: Path, root_name: str) -> None:
    bundle = source_root / "packages/shared"
    resource_root = bundle / ".apm" / root_name
    if resource_root.exists():
        shutil.rmtree(resource_root)
    resource_root.write_text("not a directory\n", encoding="utf-8")
    manifest_path = bundle / "apm.yml"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    include = f".apm/{root_name}/"
    if include not in manifest["includes"]:
        manifest["includes"].append(include)
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    snapshot = FileCatalogAdapter().load(source_root)

    report = CatalogService().validate(snapshot)

    assert any(
        item.code == "source.root" and item.path.endswith(f"/.apm/{root_name}")
        for item in report.findings
    )
    with pytest.raises(ValueError, match="source validation failed"):
        CatalogService().compose(snapshot, "shared", (), ())


@pytest.mark.parametrize("inherited", [False, True])
def test_empty_effective_profiles_are_rejected(
    source_root: Path, inherited: bool
) -> None:
    path = source_root / "catalog.json"
    catalog = json.loads(path.read_text(encoding="utf-8"))
    catalog["profiles"]["empty"] = {"extends": [], "bundles": []}
    if inherited:
        catalog["profiles"]["empty-child"] = {"extends": ["empty"], "bundles": []}
    path.write_text(json.dumps(catalog), encoding="utf-8")
    snapshot = FileCatalogAdapter().load(source_root)

    report = CatalogService().validate(snapshot)

    expected = {"catalog.json:profiles:empty"}
    if inherited:
        expected.add("catalog.json:profiles:empty-child")
    assert {
        item.path for item in report.findings if item.code == "profile.empty"
    } == expected
    with pytest.raises(ValueError, match="source validation failed"):
        CatalogService().compose(snapshot, "empty", (), ())


def test_inheritance_only_nonempty_profile_has_valid_provenance(
    source_root: Path,
) -> None:
    snapshot = FileCatalogAdapter().load(source_root)
    service = CatalogService()
    assert service.validate(snapshot).valid

    plan = service.compose(snapshot, "fullstack", (), ())
    assert plan.bundles == ("shared", "backend", "frontend")
    output = OutputAdapter().write(plan, source_root.parent / "fullstack")
    assert ProvenanceService().verify(FileCatalogAdapter().load_composed(output)).valid


@pytest.mark.parametrize(
    ("target", "valid"),
    [
        ("assets/Guide.md", False),
        ("Assets/guide.md", False),
        ("Assets/", False),
        ("assets/guide.md", True),
        ("assets/", True),
    ],
)
def test_resource_links_require_exact_file_and_directory_spelling(
    source_root: Path, target: str, valid: bool
) -> None:
    skill = source_root / "packages/shared/.apm/skills/kit-shared"
    (skill / "assets").mkdir()
    (skill / "assets/guide.md").write_text("# Guide\n", encoding="utf-8")
    path = skill / "SKILL.md"
    path.write_text(
        path.read_text(encoding="utf-8") + f"\n[Guide]({target})\n",
        encoding="utf-8",
    )

    report = CatalogService().validate(FileCatalogAdapter().load(source_root))

    assert report.valid is valid
    assert any(item.code == "links.missing" for item in report.findings) is not valid


@pytest.mark.parametrize("kind", ["instruction", "prompt"])
@pytest.mark.parametrize("closing", ["----", "---suffix"])
def test_frontmatter_rejects_partial_closing_delimiters(
    source_root: Path, kind: str, closing: str
) -> None:
    bundle = source_root / "packages/shared"
    if kind == "instruction":
        path = bundle / ".apm/instructions/kit-shared.instructions.md"
        metadata = 'description: Shared instructions.\napplyTo: "**/*.py"\n'
    else:
        path = bundle / ".apm/prompts/kit-shared.prompt.md"
        path.parent.mkdir()
        metadata = "description: Shared prompt.\n"
        manifest_path = bundle / "apm.yml"
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        manifest["includes"].append(".apm/prompts/")
        manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    path.write_text(f"---\n{metadata}{closing}\nBody.\n", encoding="utf-8")

    report = CatalogService().validate(FileCatalogAdapter().load(source_root))

    assert any(item.code == "frontmatter.parse" for item in report.findings)


@pytest.mark.parametrize("newline", ["\n", "\r\n"])
@pytest.mark.parametrize("body", ["", "\nBody.\n"])
def test_frontmatter_accepts_complete_closing_lines(
    source_root: Path, newline: str, body: str
) -> None:
    path = source_root / "packages/shared/.apm/instructions/kit-shared.instructions.md"
    text = '---\ndescription: Shared instructions.\napplyTo: "**/*.py"\n---' + body
    path.write_bytes(text.replace("\n", newline).encode("utf-8"))

    report = CatalogService().validate(FileCatalogAdapter().load(source_root))

    assert report.valid, report.findings


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("no frontmatter here", None),
        ("---\nonly header\n", None),
        ("---\nmeta: yes\n---\nbody line\nmore\n", "body line\nmore"),
    ],
)
def test_body_text_extracts_and_rejects_incorrect_frontmatter(
    text: str, expected: str | None
) -> None:
    """SKILL.md body extraction returns the text after YAML frontmatter or None when invalid."""
    assert body_text(text) == expected


def test_hidden_unicode_detection_finds_control_chars() -> None:
    """Hidden Unicode controls are detected even when nested in mappings or lists."""
    value = {"a": "visible", "b": ["ok", {"c": "bad\u200bchar"}]}
    assert contains_hidden_unicode(value)
    findings: list[Finding] = []
    check_hidden_unicode(value, "some/path", findings)
    assert any(item.code == "unicode.hidden" for item in findings)


@pytest.mark.parametrize(
    ("link", "base_is_bundle", "expected_code"),
    [
        ("https://example.org/resource", True, None),
        ("mailto:maintainer@example.org", False, None),
        ("a\\b", True, "links.path"),
        ("/absolute.md", True, "links.escape"),
        ("not-here.md", False, "links.missing"),
    ],
)
def test_link_target_various_behaviors(
    link: str, base_is_bundle: bool, expected_code: str | None
) -> None:
    """Different link targets produce no findings for allowed cases and diagnostics for invalid targets."""
    findings: list[Finding] = []
    link_target(link, "llms.txt", set(), findings, base_is_bundle=base_is_bundle)
    if expected_code is None:
        assert not findings
    else:
        assert any(f.code == expected_code for f in findings)


def test_policy_mapping_rejects_modified_policy_values() -> None:
    """Any deviation from the strict policy contract is reported as a policy.value finding."""
    modified: dict[str, object] = dict(copy.deepcopy(POLICY))
    # Mutate an expected nested child to provoke a mismatch.
    manifest = modified["manifest"]
    assert isinstance(manifest, dict)
    manifest["require_explicit_includes"] = False
    findings: list[Finding] = []
    assert not policy_mapping(modified, "apm-policy.yml", findings)
    assert any(item.code == "policy.value" for item in findings)


def test_policy_mapping_accepts_omitted_transitive_default_without_mutation() -> None:
    """Omitting APM's false default preserves the effective policy and input."""
    minimal = copy.deepcopy(POLICY)
    mcp = minimal["mcp"]
    assert isinstance(mcp, dict)
    del mcp["trust_transitive"]
    original = copy.deepcopy(minimal)
    findings: list[Finding] = []

    assert policy_mapping(minimal, "apm-policy.yml", findings)
    assert findings == []
    assert minimal == original


@pytest.mark.parametrize("value", [True, 0, 1, "false", None])
def test_policy_mapping_rejects_invalid_explicit_transitive_trust(
    value: object,
) -> None:
    """Explicit trust values must be exactly false, not merely false-like."""
    modified: dict[str, object] = dict(copy.deepcopy(POLICY))
    mcp = modified["mcp"]
    assert isinstance(mcp, dict)
    mcp["trust_transitive"] = value
    findings: list[Finding] = []

    assert not policy_mapping(modified, "apm-policy.yml", findings)
    assert any(item.code == "policy.value" for item in findings)


def test_policy_mapping_default_does_not_allow_unknown_keys() -> None:
    """Default normalization cannot turn an unknown MCP field into valid policy."""
    modified = copy.deepcopy(POLICY)
    mcp = modified["mcp"]
    assert isinstance(mcp, dict)
    del mcp["trust_transitive"]
    mcp["unknown"] = False
    findings: list[Finding] = []

    assert not policy_mapping(modified, "apm-policy.yml", findings)
    assert any(item.code == "schema.unknown" for item in findings)


def test_policy_mapping_requires_explicit_blocking_enforcement() -> None:
    """Omitted enforcement must fail because APM defaults to warn, not block."""
    modified = copy.deepcopy(POLICY)
    del modified["enforcement"]
    findings: list[Finding] = []

    assert not policy_mapping(modified, "apm-policy.yml", findings)
    assert any(item.code == "schema.missing" for item in findings)


def test_compose_raises_for_unknown_profile_and_features_and_skill_availability(
    source_root: Path,
) -> None:
    """Compose reports clear errors for unknown profiles, unknown features, and unavailable skills."""
    snapshot = FileCatalogAdapter().load(source_root)
    svc = CatalogService()
    with pytest.raises(ValueError, match="unknown profile 'missing'"):
        svc.compose(snapshot, "missing", (), ("copilot",))
    # Unknown feature.
    with pytest.raises(ValueError, match="unknown feature profile 'missingfeature'"):
        svc.compose(snapshot, "shared", ("missingfeature",), ("copilot",))
    # Duplicate session skills.
    with pytest.raises(ValueError, match="session skill identifiers must be unique"):
        svc.compose(
            snapshot, "shared", (), ("copilot",), skills=("kit-shared", "kit-shared")
        )
    # Unavailable skill not part of the selected profile.
    with pytest.raises(ValueError, match="skills unavailable in selected profile"):
        svc.compose(snapshot, "shared", (), ("copilot",), skills=("kit-backend",))


def test_parse_catalog_and_manifest_issues_are_reported(source_root: Path) -> None:
    """Malformed bundle declarations and manifest includes produce clear diagnostics."""
    root = source_root
    catalog_path = root / "catalog.json"
    catalog = json.loads(catalog_path.read_text(encoding="utf-8"))
    # Add a declared but absent bundle to exercise bundle.missing.
    catalog["bundles"]["ghost"] = {"path": "packages/ghost", "kind": "portable"}
    catalog_path.write_text(json.dumps(catalog, indent=2), encoding="utf-8")

    # Corrupt a manifest to exercise manifest.includes and manifest.dependencies checks.
    manifest_path = root / "packages/backend/apm.yml"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["includes"] = []
    manifest["dependencies"] = {"unexpected": True}
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")

    report = CatalogService().validate(FileCatalogAdapter().load(root))
    codes = {f.code for f in report.findings}
    # Either an explicit missing bundle finding or a bundle root complaint is acceptable.
    assert "bundle.missing" in codes or "bundle.root" in codes
    assert any(
        "manifest.includes" in f.code or "manifest.includes" in f.message
        for f in report.findings
    )
    assert any(
        "manifest.dependencies" in f.code or "manifest.dependencies" in f.message
        for f in report.findings
    )


def test_validate_skill_frontmatter_and_body_errors(source_root: Path) -> None:
    """SKILL.md frontmatter shape, parent path, and body delimiters are validated."""
    skill = source_root / "packages/shared/.apm/skills/kit-shared/SKILL.md"
    # Remove YAML delimiters to provoke a skill.body error.
    skill.write_text(
        "name: kit-shared\ndescription: Shared skill.\n\nBody without frontmatter.\n",
        encoding="utf-8",
    )

    report = CatalogService().validate(FileCatalogAdapter().load(source_root))
    assert any(
        item.code in {"skill.frontmatter", "skill.body"} for item in report.findings
    )


def test_effective_bundles_raises_for_unknown_profile() -> None:
    """Effective bundle resolution raises when a requested profile is unknown."""
    catalog = Catalog(
        budgets=(
            ("policy_lines", 120),
            ("skill_body_lines", 300),
            ("description_chars", 350),
            ("profile_description_chars", 6500),
        ),
        bundles=(Bundle(kind=BundleKind.PORTABLE, name="b", path="packages/b"),),
        profiles=(Profile(bundles=("b",), extends=(), name="p"),),
        schema_version=1,
        supported_runtimes=("copilot", "claude"),
        version="0.1.0",
    )
    with pytest.raises(ValueError, match=r"unknown profile 'x'"):
        effective_bundles(catalog, ("x",))


def test_exact_mapping_string_list_and_same_value_helpers() -> None:
    """exact_mapping, string_list and same_value validate shapes and values."""
    findings: list[Finding] = []
    # Non-mapping value.
    assert exact_mapping(1, {"a"}, "p", findings) is None
    assert any(f.code == "schema.mapping" for f in findings)

    findings.clear()
    # Missing and unknown fields.
    value = {"known": 1}
    res = exact_mapping(value, {"expected"}, "p", findings)
    assert res is not None
    assert any(f.code == "schema.missing" for f in findings)
    findings.clear()
    res = exact_mapping({"expected": 1, "extra": 2}, {"expected"}, "p", findings)
    assert any(f.code == "schema.unknown" for f in findings)

    findings.clear()
    # String list validations.
    assert string_list("nope", "p", findings) is None
    assert any(f.code == "schema.list" for f in findings)
    findings.clear()
    assert string_list(["ok", ""], "p", findings) is None
    assert any(f.code == "schema.string" for f in findings)
    findings.clear()
    assert string_list(["dup", "dup"], "p", findings) == ("dup", "dup")
    assert any(f.code == "schema.duplicate" for f in findings)

    # Same value comparisons.
    assert same_value({"a": [1, 2]}, {"a": [1, 2]})
    assert not same_value({"a": [1]}, {"a": [1, 2]})
    assert not same_value(1, "1")


def test_policy_mapping_nested_security_mismatch_reports() -> None:
    """_policy mapping reports when nested security child values differ from expectation."""
    modified: dict[str, object] = dict(POLICY)
    assert isinstance(modified, dict)
    security_value = modified.get("security")
    if isinstance(security_value, dict):
        nested = dict(security_value)
    else:
        nested: dict[str, object] = {}
    nested["integrity"] = {"require_hashes": False}
    modified["security"] = nested
    findings: list[Finding] = []
    assert not policy_mapping(modified, "apm-policy.yml", findings)
    assert any(f.code == "policy.value" for f in findings)


def make_doc(
    relative_path: str,
    text: str | None = None,
    frontmatter: object | None = None,
    *,
    is_symlink: bool = False,
    parse_error: bool = False,
    frontmatter_error: bool = False,
) -> SourceDocument:
    """Helper to build SourceDocument records for bundle tests."""
    return SourceDocument(
        content=(text or "").encode("utf-8"),
        frontmatter=frontmatter,
        frontmatter_error=frontmatter_error,
        is_directory=False,
        is_symlink=is_symlink,
        parse_error=parse_error,
        relative_path=relative_path,
        text=text,
        yaml_value=None,
    )


def make_bundle(
    name: str, files: list[SourceDocument], manifest: object | None
) -> BundleSource:
    """Helper to build a minimal BundleSource for included/skill record tests."""
    manifest_doc = files[0] if files else make_doc("apm.yml", "---\nname: x\n---")
    return BundleSource(
        apm_exists=True,
        files=tuple(files),
        kind="portable",
        manifest=manifest,
        manifest_document=manifest_doc,
        manifest_error=False,
        manifest_is_symlink=False,
        name=name,
        path=f"packages/{name}",
        root_is_symlink=False,
    )


def test_symlinked_bundle_source_is_reported_once() -> None:
    """A symlinked bundle root is one defect, not one finding per check."""
    source = replace(make_bundle("x", [], None), root_is_symlink=True)
    definition = Bundle(kind=BundleKind.PORTABLE, name="x", path="packages/x")
    findings: list[Finding] = []

    check_bundle_source(definition, source, findings)

    assert [item.code for item in findings] == ["bundle.root"]


def test_included_paths_various_edge_cases() -> None:
    """included_paths reports manifest shape and include path problems in many scenarios."""
    findings: list[Finding] = []
    # Use a BundleSource with manifest_error True.
    bs = BundleSource(
        apm_exists=True,
        files=(),
        kind="portable",
        manifest=None,
        manifest_document=make_doc("apm.yml", ""),
        manifest_error=True,
        manifest_is_symlink=False,
        name="x",
        path="packages/x",
        root_is_symlink=False,
    )
    findings.clear()
    assert included_paths(bs, findings, "0.1.0", ("copilot",)) == ()
    assert any(f.code == "manifest.read" for f in findings)

    # Manifest not an object.
    bs = make_bundle("x", [], 1)
    findings.clear()
    assert included_paths(bs, findings, "0.1.0", ("copilot",)) == ()
    assert any(f.code == "manifest.schema" for f in findings)

    # Includes empty list.
    manifest = {
        "name": "x",
        "version": "0.1.0",
        "targets": ["copilot"],
        "includes": [],
        "dependencies": {},
        "executables": {},
        "license": "MIT",
    }
    sd = make_doc("references/guide.md", "content")
    bs = make_bundle("x", [sd], manifest)
    findings.clear()
    assert included_paths(bs, findings, "0.1.0", ("copilot",)) == ()
    assert any(f.code == "manifest.includes" for f in findings)

    # Include not beneath .apm.
    manifest["includes"] = ["apm/bad"]
    bs = make_bundle("x", [sd], manifest)
    findings.clear()
    included_paths(bs, findings, "0.1.0", ("copilot",))
    assert any("beneath .apm" in f.message for f in findings)

    # Include escapes .apm.
    manifest["includes"] = [".apm/../escape"]
    bs = make_bundle("x", [sd], manifest)
    findings.clear()
    included_paths(bs, findings, "0.1.0", ("copilot",))
    assert any("escapes .apm" in f.message for f in findings)

    # Include has no resources.
    manifest["includes"] = [".apm/nothing"]
    bs = make_bundle("x", [sd], manifest)
    findings.clear()
    included_paths(bs, findings, "0.1.0", ("copilot",))
    assert any("has no resources" in f.message for f in findings)


def test_skill_records_detects_various_document_issues() -> None:
    """skill_records flags symlinks, parse/frontmatter errors, instruction and skill problems."""

    sd1 = make_doc("apm/links.md", "text", is_symlink=True)
    sd2 = make_doc("apm/broken.md", "text", parse_error=True)
    sd3 = make_doc(
        "apm/inst.instructions.md", "text", frontmatter=None, frontmatter_error=True
    )
    sd4 = make_doc(
        "skills/kit-bad/SKILL.md",
        "name: kit-bad\ndescription: x\n---\nbody",
        frontmatter={"name": "not-a-kit", "description": "x"},
    )
    sd5 = make_doc(
        "skills/kit-good/SKILL.md",
        "---\nmeta: yes\n---\nbodyline1\nbodyline2",
        frontmatter={"name": "kit-good", "description": "ok"},
    )
    bs = BundleSource(
        apm_exists=True,
        files=(sd1, sd2, sd3, sd4, sd5),
        kind="portable",
        manifest=None,
        manifest_document=make_doc("apm.yml", ""),
        manifest_error=False,
        manifest_is_symlink=False,
        name="x",
        path="packages/x",
        root_is_symlink=False,
    )
    findings: list[Finding] = []
    records = skill_records((bs,), findings, description_limit=1, body_limit=1)
    codes = {f.code for f in findings}
    assert "source.symlink" in codes
    assert "source.parse" in codes
    assert "instruction.frontmatter" in codes or "frontmatter.parse" in codes
    assert (
        "skill.name" in codes or "skill.parent" in codes or "skill.description" in codes
    )
    # Valid skill should be in records.
    assert "kit-good" in records


def test_validate_reports_invalid_native_assets(source_root: Path) -> None:
    """Catalog validation reports when native assets are malformed in a bundle."""
    asset_path = (
        source_root
        / "packages"
        / "shared"
        / ".apm"
        / "skills"
        / "kit-shared"
        / "assets"
        / "agents.json"
    )
    asset_path.parent.mkdir(parents=True, exist_ok=True)
    # Write an object missing the required 'roles' field.
    asset_path.write_text('{"schema_version": 1}', encoding="utf-8")

    report = CatalogService().validate(FileCatalogAdapter().load(source_root))
    assert any(f.code == "native.assets" for f in report.findings)


def test_parse_bundles_and_profiles_and_references_and_cycles() -> None:
    """Low-level parsing helpers report schema and reference errors for bundles and profiles."""
    findings: list[Finding] = []
    # Non-mapping bundles/profiles.
    assert parse_bundles(1, findings) is None
    assert any(f.code == "catalog.bundles" for f in findings)
    findings.clear()
    assert parse_profiles(1, findings) is None
    assert any(f.code == "catalog.profiles" for f in findings)

    findings.clear()
    # Check references for unknown bundles and profiles.
    bundles = (Bundle(kind=BundleKind.PORTABLE, name="b1", path="p1"),)
    profiles = (Profile(bundles=("missing",), extends=("x",), name="p"),)
    check_references(bundles, profiles, findings)
    assert any(
        "unknown bundle" in f.message or "extends unknown" in f.message
        for f in findings
    )
    findings.clear()

    # Detect cycles.
    profiles_cycle = (
        Profile(bundles=("b1",), extends=("p2",), name="p1"),
        Profile(bundles=("b1",), extends=("p1",), name="p2"),
    )
    check_profile_cycles(profiles_cycle, findings)
    assert any(f.code == "profile.cycle" for f in findings)


def test_link_target_unsupported_scheme_and_empty_path() -> None:
    """_links with unsupported schemes produce a scheme finding; empty paths are ignored."""
    findings: list[Finding] = []
    link_target(
        "ftp://example.com/resource", "doc.md", set(), findings, base_is_bundle=True
    )
    assert any(f.code == "links.scheme" for f in findings)

    findings.clear()
    # Empty path produces no finding.
    link_target("", "doc.md", set(), findings, base_is_bundle=True)
    assert not findings


@pytest.mark.parametrize(
    ("opening", "closing"),
    [("```python", "```"), ("~~~~python", "~~~~~"), ("   ```python", "   ```")],
)
def test_fenced_python_generics_are_not_markdown_links(
    opening: str, closing: str
) -> None:
    text = (
        f"{opening}\n"
        "def logged[**P, R](function: Callable[P, R]) -> Callable[P, R]: ...\n"
        "[example](../../outside.md)\n"
        f"{closing}\n"
        "[real](real.md)\n"
    )
    document = SourceDocument(
        content=text.encode(),
        frontmatter=None,
        frontmatter_error=False,
        is_directory=False,
        is_symlink=False,
        parse_error=False,
        relative_path="guide.md",
        text=text,
        yaml_value=None,
    )
    findings: list[Finding] = []

    check_links(document, {"real.md"}, findings, base_is_bundle=True)

    assert findings == []


def test_real_unsafe_link_after_a_code_fence_is_still_rejected() -> None:
    text = "```python\nvalue = 1\n```\n[unsafe](../../outside.md)\n"
    document = SourceDocument(
        content=text.encode(),
        frontmatter=None,
        frontmatter_error=False,
        is_directory=False,
        is_symlink=False,
        parse_error=False,
        relative_path="guide.md",
        text=text,
        yaml_value=None,
    )
    findings: list[Finding] = []

    check_links(document, set(), findings, base_is_bundle=True)

    assert [finding.code for finding in findings] == ["links.escape"]


def test_check_links_ignores_nontext_documents() -> None:
    """Unreadable/non-text documents have no Markdown links to inspect."""
    doc = SourceDocument(
        content=b"",
        frontmatter=None,
        frontmatter_error=False,
        is_directory=False,
        is_symlink=False,
        parse_error=False,
        relative_path="README.md",
        text=None,
        yaml_value=None,
    )
    findings: list[Finding] = []
    check_links(doc, set(), findings, base_is_bundle=True)
    assert findings == []


def test_policy_mapping_rejects_non_mapping() -> None:
    """Non-mapping policy values are rejected with a schema.mapping finding."""
    findings: list[Finding] = []
    assert not policy_mapping(1, "apm-policy.yml", findings)
    assert any(f.code == "schema.mapping" for f in findings)


def test_link_index_contains_files_and_every_ancestor_directory() -> None:
    """A link may name a file or any directory above a source file."""
    index = link_index(["skills/a/SKILL.md", "skills/a/assets/x.md", "llms.txt"])

    assert index == {
        "skills",
        "skills/a",
        "skills/a/assets",
        "skills/a/SKILL.md",
        "skills/a/assets/x.md",
        "llms.txt",
    }


def test_link_index_never_matches_an_empty_or_partial_name() -> None:
    """Only whole path segments match; the empty target is never present."""
    index = link_index(["skills/abc/SKILL.md"])

    assert "" not in index
    assert "skills/ab" not in index
    assert "skills/abc" in index


def _unicode_snapshot(
    root: Path,
    text: str | None,
    *,
    root_documents: tuple[SourceDocument, ...] = (),
) -> CatalogSnapshot:
    """Build a snapshot whose catalog, policy, manifest and skill hold ``text``."""
    bundle = BundleSource(
        apm_exists=True,
        files=(make_doc("skills/kit-x/SKILL.md", text),),
        kind="portable",
        manifest=None,
        manifest_document=make_doc("apm.yml", text),
        manifest_error=False,
        manifest_is_symlink=False,
        name="x",
        path="packages/x",
        root_is_symlink=False,
    )
    return CatalogSnapshot(
        bundles=(bundle,),
        catalog=None,
        catalog_document=make_doc("catalog.json", text),
        catalog_error=False,
        policy=None,
        policy_document=make_doc("apm-policy.yml", text),
        policy_error=False,
        root=root,
        root_documents=root_documents,
        root_paths=(),
        root_symlinks=(),
        root_is_symlink=False,
    )


@pytest.mark.parametrize("text", [None, ""])
def test_source_unicode_check_finds_nothing_in_unreadable_or_empty_text(
    tmp_path: Path, text: str | None
) -> None:
    """Binary (no text) and empty documents hold no hidden Unicode to report."""
    findings: list[Finding] = []

    check_source_unicode(_unicode_snapshot(tmp_path, text), findings)

    assert findings == []


def test_source_unicode_check_names_each_source_holding_hidden_text(
    tmp_path: Path,
) -> None:
    """Every captured text source is scanned and reported at its own path."""
    findings: list[Finding] = []

    check_source_unicode(_unicode_snapshot(tmp_path, "bad\u200btext"), findings)

    assert [(item.code, item.path) for item in findings] == [
        ("unicode.hidden", "catalog.json"),
        ("unicode.hidden", "apm-policy.yml"),
        ("unicode.hidden", "packages/x/apm.yml"),
        ("unicode.hidden", "packages/x/.apm/skills/kit-x/SKILL.md"),
    ]


def test_unreadable_root_document_reports_only_a_read_failure(tmp_path: Path) -> None:
    """A root document without decoded text is unreadable, not hidden Unicode."""
    document = make_doc("AGENTS.md", None)
    snapshot = _unicode_snapshot(tmp_path, "ok", root_documents=(document,))
    findings: list[Finding] = []

    check_root_documentation(snapshot, {"AGENTS.md": document}, findings)

    assert [(item.code, item.path) for item in findings] == [("docs.read", "AGENTS.md")]
