"""Completeness and configuration-facade regressions for the expanded toolkit."""

from collections.abc import Iterator
import json
import os
from pathlib import Path
import shutil
import sys

import pytest
from scripts.checks.coverage import check
from scripts.checks.coverage.baseline import (
    asset_failures,
    baseline_identity_failures,
    baseline_sections,
    read_asset_index,
)
from scripts.checks.coverage.bundles import replacement_failures, scan_bundles
from scripts.checks.coverage.editor import editor_task_failures
from scripts.checks.coverage.inputs import read_json
from scripts.checks.coverage.mcp import active_mcp_manifests, integration_failures
from scripts.checks.coverage.policy import policy_failures
from scripts.checks.resources import check as check_resources
import yaml

from agent_kit.core.guards import is_json_object

if sys.platform == "win32":
    import _winapi

_ROOT = Path(__file__).resolve().parents[3]
# Cases share a copied capability tree, and one checks all of it; `task check` skips them.
pytestmark = pytest.mark.slow
# Size and modification time of each file, ``None`` for a folder, by relative path.
type _Entries = dict[Path, tuple[int, int] | None]


def _entries(root: Path) -> _Entries:
    """Return the entries of every file and folder below ``root``."""
    entries: _Entries = {}
    pending = [root]
    while pending:
        with os.scandir(pending.pop()) as listing:
            for entry in listing:
                path = Path(entry.path)
                if entry.is_dir():
                    entries[path.relative_to(root)] = None
                    pending.append(path)
                else:
                    stat = entry.stat()
                    entries[path.relative_to(root)] = (stat.st_size, stat.st_mtime_ns)
    return entries


def _restore(root: Path, source: Path, expected: _Entries) -> None:
    """Make ``root`` match ``source`` by copying back only the entries that differ.

    Args:
        root (Path): Tree a case may have changed.
        source (Path): Unchanged tree with the original content.
        expected (_Entries): Entries of ``source``.
    """
    actual = _entries(root)
    # Children sort after their folder: reverse order removes them before it, and
    # forward order recreates the folder before them.
    for relative in sorted(actual.keys() - expected.keys(), reverse=True):
        if actual[relative] is None:
            (root / relative).rmdir()
        else:
            (root / relative).unlink()
    for relative, signature in sorted(expected.items()):
        if relative in actual and actual[relative] == signature:
            continue
        if signature is None:
            (root / relative).mkdir()
        else:
            shutil.copy2(source / relative, root / relative)


def _coverage(root: Path) -> dict[str, object]:
    """Return the decoded coverage inventory below ``root``."""
    raw = read_json(root / ".agents/agentic-setup/coverage.json")
    assert is_json_object(raw)
    return raw


def _sections(root: Path) -> dict[str, dict[str, object]]:
    """Return the coverage baseline sections, which must be valid."""
    sections, failures = baseline_sections(_coverage(root))
    assert failures == []
    return sections


def _replacement_failures(root: Path) -> list[str]:
    """Check each recorded replacement against the bundles below ``root``."""
    raw = _coverage(root)
    exclusions = raw["exclusions"]
    assert is_json_object(exclusions)
    bundles, _ = scan_bundles(root)
    return replacement_failures(
        root,
        _sections(root),
        exclusions=exclusions,
        prompt_files=raw["prompt_files"],
        bundles=bundles,
    )


@pytest.fixture(scope="module")
def coverage_inputs(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """Read source once into a tree that no case mutates."""
    root = tmp_path_factory.mktemp("coverage-inputs")
    for directory in (".apm", "packages", ".agents/agentic-setup", ".vscode"):
        shutil.copytree(
            _ROOT / directory,
            root / directory,
            ignore=shutil.ignore_patterns("__pycache__"),
        )
    for name in (
        "Taskfile.yml",
        ".mcp.json",
        "scripts/verify.py",
        "scripts/checks/__init__.py",
        "scripts/checks/docs.py",
        "scripts/checks/coverage/editor.py",
        "scripts/checks/resources.py",
    ):
        target = root / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(_ROOT / name, target)
    return root


@pytest.fixture(scope="module")
def coverage_entries(coverage_inputs: Path) -> _Entries:
    """Record the read-only tree's entries once to detect what a case changed."""
    return _entries(coverage_inputs)


@pytest.fixture(scope="module")
def shared_root(
    tmp_path_factory: pytest.TempPathFactory, coverage_inputs: Path
) -> Path:
    """Copy the read-only tree once into the tree that mutating cases share."""
    root = tmp_path_factory.mktemp("covered-root")
    shutil.copytree(coverage_inputs, root, dirs_exist_ok=True)
    return root


@pytest.fixture
def covered_root(
    shared_root: Path, coverage_inputs: Path, coverage_entries: _Entries
) -> Iterator[Path]:
    """Lend the shared tree to one case, then restore it so no case sees another's."""
    yield shared_root
    _restore(shared_root, coverage_inputs, coverage_entries)


def test_all_original_capabilities_have_a_disposition(coverage_inputs: Path) -> None:
    """Missing capabilities are a failing manifest contract, not an unstated reduction."""
    assert check(coverage_inputs) == []


def test_duplicate_inventory_json_key_has_a_stable_input_diagnostic(
    tmp_path: Path,
) -> None:
    """Duplicate source entries remain rejected with their domain diagnostic."""
    path = tmp_path / "coverage.json"
    path.write_text('{"skills": {}, "skills": {}}', encoding="utf-8")

    with pytest.raises(ValueError, match="duplicate coverage or asset key"):
        read_json(path)


def test_deleted_skill_replacement_fails_coverage(covered_root: Path) -> None:
    """Removing an actual replacement cannot leave the coverage promise green."""
    path = (
        covered_root / "packages/shared/.apm/skills/kit-hexagonal-architecture/SKILL.md"
    )
    path.unlink()

    assert any(
        "hexagonal-architecture" in item for item in _replacement_failures(covered_root)
    )


def test_unknown_original_inventory_entry_fails_coverage(covered_root: Path) -> None:
    """The fixed baseline cannot change without a deliberate reviewed inventory update."""
    path = covered_root / ".agents/agentic-setup/coverage.json"
    coverage = json.loads(path.read_text(encoding="utf-8"))
    coverage["skills"]["new-unreviewed"] = "kit-test-first"
    path.write_text(json.dumps(coverage), encoding="utf-8")

    _, failures = baseline_sections(_coverage(covered_root))

    assert any("74" in item for item in failures)


def test_original_inventory_cannot_change_while_preserving_count(
    covered_root: Path,
) -> None:
    """An equal-size replacement is not the same original capability inventory."""
    path = covered_root / ".agents/agentic-setup/coverage.json"
    coverage = json.loads(path.read_text(encoding="utf-8"))
    target = coverage["skills"].pop("hexagonal-architecture")
    coverage["skills"]["invented-baseline-entry"] = target
    path.write_text(json.dumps(coverage), encoding="utf-8")

    exclusions = coverage["exclusions"]

    assert any(
        "baseline" in item
        for item in baseline_identity_failures(_sections(covered_root), exclusions)
    )


def test_editor_wrapper_cannot_call_an_unknown_task(covered_root: Path) -> None:
    """Workspace commands remain thin wrappers around the canonical task runner."""
    path = covered_root / ".vscode/tasks.json"
    tasks = json.loads(path.read_text(encoding="utf-8"))
    tasks["tasks"][0]["args"] = ["unknown-command"]
    path.write_text(json.dumps(tasks), encoding="utf-8")

    assert any("Taskfile" in item for item in editor_task_failures(covered_root))


def test_editor_wrapper_cannot_override_the_workspace_folder(
    covered_root: Path,
) -> None:
    """Workspace commands run where the Taskfile is, the VS Code default."""
    path = covered_root / ".vscode/tasks.json"
    tasks = json.loads(path.read_text(encoding="utf-8"))
    tasks["tasks"][0]["options"] = {"cwd": "${fileDirname}"}
    path.write_text(json.dumps(tasks), encoding="utf-8")

    assert any(
        "default workspace folder" in item
        for item in editor_task_failures(covered_root)
    )


def test_unreviewed_active_mcp_server_is_rejected(covered_root: Path) -> None:
    """An unreviewed server cannot be added to the active host manifests."""
    path = covered_root / ".mcp.json"
    config = json.loads(path.read_text(encoding="utf-8"))
    config["mcpServers"]["unapproved"] = {"type": "http", "url": "https://example.org"}
    path.write_text(json.dumps(config), encoding="utf-8")

    assert any(
        "reviewed read-only set" in item for item in active_mcp_manifests(covered_root)
    )


def test_active_github_server_cannot_be_widened(covered_root: Path) -> None:
    """The GitHub server stays limited to the reviewed read-only tools."""
    path = covered_root / ".vscode/mcp.json"
    config = json.loads(path.read_text(encoding="utf-8"))
    config["servers"]["github"]["headers"]["X-MCP-Readonly"] = "false"
    path.write_text(json.dumps(config), encoding="utf-8")

    assert any(
        "reviewed read-only set" in item for item in active_mcp_manifests(covered_root)
    )


def test_active_mcp_host_manifests_must_match(covered_root: Path) -> None:
    """Claude and VS Code expose the same reviewed server definitions."""
    path = covered_root / ".vscode/mcp.json"
    config = json.loads(path.read_text(encoding="utf-8"))
    config["servers"]["context7"]["url"] = "https://unreviewed.example/mcp"
    path.write_text(json.dumps(config), encoding="utf-8")

    assert any(
        "reviewed read-only set" in item for item in active_mcp_manifests(covered_root)
    )


def test_consumer_apm_policy_must_name_reviewed_servers(covered_root: Path) -> None:
    """An empty allow list would park every delivered MCP server."""
    path = covered_root / ".apm/skills/kit-apm-adopt/assets/apm-policy.yml.template"
    policy = yaml.safe_load(path.read_text(encoding="utf-8"))
    policy["mcp"]["allow"] = []
    path.write_text(yaml.safe_dump(policy), encoding="utf-8")

    assert any("named and reviewed" in item for item in policy_failures(covered_root))


@pytest.mark.parametrize(
    "missing",
    [
        "lfr-ai/agent-kit/packages/*",
        "lfr-ai/agent-kit/profiles/starters/*",
        "lfr-ai/agent-kit/profiles/native/*",
    ],
)
def test_consumer_apm_policy_must_allow_profile_dependencies(
    tmp_path: Path, missing: str
) -> None:
    """The selected profile and its package closure remain explicitly allow-listed."""
    relative = ".apm/skills/kit-apm-adopt/assets/apm-policy.yml.template"
    path = tmp_path / relative
    path.parent.mkdir(parents=True)
    shutil.copyfile(_ROOT / relative, path)
    policy = yaml.safe_load(path.read_text(encoding="utf-8"))
    policy["dependencies"]["allow"].remove(missing)
    path.write_text(yaml.safe_dump(policy), encoding="utf-8")

    assert any(
        "Agent Kit profiles and source packages" in item
        for item in policy_failures(tmp_path)
    )


def test_consumer_apm_policy_allows_only_profile_and_source_paths(
    tmp_path: Path,
) -> None:
    """The shipped consumer policy has the narrow package source allowlist."""
    relative = ".apm/skills/kit-apm-adopt/assets/apm-policy.yml.template"
    path = tmp_path / relative
    path.parent.mkdir(parents=True)
    shutil.copyfile(_ROOT / relative, path)

    assert policy_failures(tmp_path) == []


def test_consumer_apm_policy_omits_defaulted_transitive_trust(
    tmp_path: Path,
) -> None:
    """Consumer policy templates rely on APM's default false value."""
    relative = ".apm/skills/kit-apm-adopt/assets/apm-policy.yml.template"
    path = tmp_path / relative
    path.parent.mkdir(parents=True)
    shutil.copyfile(_ROOT / relative, path)
    policy = yaml.safe_load(path.read_text(encoding="utf-8"))
    policy["mcp"]["trust_transitive"] = False
    path.write_text(yaml.safe_dump(policy), encoding="utf-8")

    assert any(
        "omit APM-defaulted transitive trust" in item
        for item in policy_failures(tmp_path)
    )


def test_consumer_apm_policy_cannot_deny_all_executables(covered_root: Path) -> None:
    """A blanket executable denial would park every delivered hook and server."""
    path = covered_root / ".apm/skills/kit-apm-adopt/assets/apm-policy.yml.template"
    policy = yaml.safe_load(path.read_text(encoding="utf-8"))
    policy["executables"] = {"deny_all": True}
    path.write_text(yaml.safe_dump(policy), encoding="utf-8")

    assert any("named and reviewed" in item for item in policy_failures(covered_root))


def test_broken_template_is_detected_without_rendering_it(covered_root: Path) -> None:
    """Resource files receive syntax validation even when their feature is inactive."""
    path = (
        covered_root
        / "packages/shared/.apm/skills/kit-editor/assets/settings.json.template"
    )
    path.write_text("{broken", encoding="utf-8")

    _, failures = scan_bundles(covered_root)

    assert any("template" in item for item in failures)


def _write_skill(bundle: Path, folder: str, text: str) -> None:
    """Write one ``SKILL.md`` below ``bundle``."""
    path = bundle / "skills" / folder / "SKILL.md"
    path.parent.mkdir(parents=True)
    path.write_text(text, encoding="utf-8")


@pytest.mark.parametrize(
    "text",
    [
        "---\nname: [unclosed\n---\nBody.\n",
        "Preface.\n---\nname: hidden\n---\nBody.\n",
        "---\nname: unterminated\n",
        "---\nname: twice\nname: twice\n---\nBody.\n",
    ],
)
def test_unreadable_skill_metadata_is_a_finding(tmp_path: Path, text: str) -> None:
    """Broken frontmatter is reported per skill instead of aborting the gate."""
    _write_skill(tmp_path / ".apm", "broken", text)

    bundles, failures = scan_bundles(tmp_path)

    skill = Path(".apm/skills/broken/SKILL.md")
    assert failures == [f"{skill}: invalid skill metadata"]
    assert bundles.skills == {}


def test_duplicate_skill_names_are_reported(tmp_path: Path) -> None:
    """A second skill cannot silently replace the first one with the same name."""
    _write_skill(tmp_path / ".apm", "first", "---\nname: same\n---\n")
    _write_skill(tmp_path / "packages/extra/.apm", "second", "---\nname: same\n---\n")

    _, failures = scan_bundles(tmp_path)

    assert failures == ["duplicate skill same"]


def test_bundle_scan_does_not_follow_directory_links(
    tmp_path_factory: pytest.TempPathFactory,
) -> None:
    """Linked bundle folders cannot pull capabilities from outside the repository."""
    root = tmp_path_factory.mktemp("root")
    outside = tmp_path_factory.mktemp("outside")
    _write_skill(outside, "foreign", "---\nname: foreign\n---\n")
    (outside / "prompts").mkdir()
    (outside / "prompts/foreign.prompt.md").write_text("Prompt.\n", encoding="utf-8")
    (outside / "foreign.instructions.md").write_text("Rule.\n", encoding="utf-8")
    links = [root / ".apm", root / "packages/linked/.apm"]
    links[1].parent.mkdir(parents=True)
    try:
        for link in links:
            if sys.platform == "win32":
                _winapi.CreateJunction(str(outside), str(link))
            else:
                link.symlink_to(outside, target_is_directory=True)
    except OSError as error:
        pytest.skip(f"cannot create a directory link: {error}")

    bundles, failures = scan_bundles(root)

    assert (bundles.skills, bundles.prompts, bundles.instructions) == ({}, set(), set())
    assert failures == []


def test_asset_index_cannot_escape_the_repository(covered_root: Path) -> None:
    """A copied resource reference must not reach outside the declared toolkit."""
    path = covered_root / ".agents/agentic-setup/assets.json"
    index = json.loads(path.read_text(encoding="utf-8"))
    index["assets"]["backend-blueprint"] = ["../outside.py"]
    path.write_text(json.dumps(index), encoding="utf-8")

    assets = read_asset_index(covered_root)
    assert assets is not None

    assert any(
        "unsafe asset" in item
        for item in asset_failures(
            covered_root, assets, _sections(covered_root)["assets"]
        )
    )


def test_no_mcp_can_be_declared_active_in_the_resource_inventory(
    covered_root: Path,
) -> None:
    """A template catalog cannot be used as silent permission to start a service."""
    path = (
        covered_root
        / "packages/shared/.apm/skills/kit-editor/assets/integration-catalog.json"
    )
    catalog = json.loads(path.read_text(encoding="utf-8"))
    catalog["default_active"] = ["github"]
    path.write_text(json.dumps(catalog), encoding="utf-8")

    assert any(
        "implicit active" in item
        for item in integration_failures(covered_root, _sections(covered_root))
    )


def test_skill_identity_is_not_sufficient_resource_coverage(covered_root: Path) -> None:
    """A retained skill ID must not hide the loss of its usable resource depth."""
    path = covered_root / "packages/shared/.apm/skills/kit-change-plan/references"
    shutil.rmtree(path)

    assert any("reference" in item for item in check_resources(covered_root))


def test_native_mcp_template_wrapper_is_not_interchangeable(
    covered_root: Path,
) -> None:
    path = (
        covered_root
        / "packages/shared/.apm/skills/kit-editor/assets/mcp-vscode.json.template"
    )
    content = json.loads(path.read_text(encoding="utf-8"))
    path.write_text(json.dumps({"mcpServers": content["servers"]}), encoding="utf-8")
    assert any(
        "MCP template" in item
        for item in integration_failures(covered_root, _sections(covered_root))
    )


def test_native_mcp_templates_cannot_silently_disagree(covered_root: Path) -> None:
    path = (
        covered_root
        / "packages/shared/.apm/skills/kit-editor/assets/mcp-claude.json.template"
    )
    content = json.loads(path.read_text(encoding="utf-8"))
    content["mcpServers"]["github"]["url"] = "https://unreviewed.example/mcp"
    path.write_text(json.dumps(content), encoding="utf-8")
    assert any(
        "MCP template" in item
        for item in integration_failures(covered_root, _sections(covered_root))
    )


def test_optional_mcp_template_matches_reviewed_public_endpoints(
    covered_root: Path,
) -> None:
    path = (
        covered_root
        / "packages/shared/.apm/skills/kit-editor/assets/mcp-optional.json.template"
    )
    config = json.loads(path.read_text(encoding="utf-8"))
    config["mcpServers"]["context7"]["url"] = "https://unreviewed.example/mcp"
    path.write_text(json.dumps(config), encoding="utf-8")

    assert any(
        "optional MCP template" in item
        for item in integration_failures(covered_root, _sections(covered_root))
    )


def test_mcp_catalog_entry_cannot_lose_native_setup(covered_root: Path) -> None:
    path = (
        covered_root
        / "packages/shared/.apm/skills/kit-editor/assets/mcp-vscode.json.template"
    )
    content = json.loads(path.read_text(encoding="utf-8"))
    del content["servers"]["terraform"]
    path.write_text(json.dumps(content), encoding="utf-8")
    assert any(
        "MCP template" in item
        for item in integration_failures(covered_root, _sections(covered_root))
    )


@pytest.mark.parametrize(
    ("template", "wrapper"),
    [
        ("mcp-vscode.json.template", "servers"),
        ("mcp-claude.json.template", "mcpServers"),
    ],
)
@pytest.mark.parametrize(
    ("server", "flag"),
    [
        ("azure", "--read-only"),
        ("terraform", "--toolsets=registry"),
        ("playwright", "--isolated"),
        ("playwright", "--headless"),
        ("chrome-devtools", "--isolated"),
        ("chrome-devtools", "--headless"),
        ("chrome-devtools", "--no-usage-statistics"),
        ("chrome-devtools", "--no-performance-crux"),
    ],
)
def test_mcp_templates_keep_their_hardening_flags(
    covered_root: Path, template: str, wrapper: str, server: str, flag: str
) -> None:
    """Read-only, isolation and telemetry opt-outs cannot be dropped from a template."""
    path = covered_root / "packages/shared/.apm/skills/kit-editor/assets" / template
    content = json.loads(path.read_text(encoding="utf-8"))
    content[wrapper][server]["args"].remove(flag)
    path.write_text(json.dumps(content), encoding="utf-8")

    assert any(
        "invalid MCP template transport" in item
        for item in integration_failures(covered_root, _sections(covered_root))
    )


@pytest.mark.parametrize(
    ("command", "args"),
    [
        ("npx", ["--yes", "shadcn@REVIEWED_VERSION", "mcp"]),
        ("node", ["shadcn@REVIEWED_VERSION", "mcp"]),
        ("bunx", ["shadcn@REVIEWED_VERSION", "mcp"]),
        ("bunx", ["shadcn@REVIEWED_VERSION", "--bun", "mcp"]),
    ],
)
def test_native_mcp_templates_require_bun_runtime(
    covered_root: Path, command: str, args: list[str]
) -> None:
    for template, wrapper in (
        ("mcp-vscode.json.template", "servers"),
        ("mcp-claude.json.template", "mcpServers"),
    ):
        path = covered_root / "packages/shared/.apm/skills/kit-editor/assets" / template
        content = json.loads(path.read_text(encoding="utf-8"))
        content[wrapper]["shadcn"].update(command=command, args=args)
        path.write_text(json.dumps(content), encoding="utf-8")

    assert any(
        "invalid MCP template transport" in item
        for item in integration_failures(covered_root, _sections(covered_root))
    )


def test_script_disposition_cannot_claim_nonexistent_implementation(
    covered_root: Path,
) -> None:
    path = covered_root / ".agents/agentic-setup/coverage.json"
    content = json.loads(path.read_text(encoding="utf-8"))
    content["scripts"]["quality-gate/scripts/run_gate.py"] = "invented-green-gate"
    path.write_text(json.dumps(content), encoding="utf-8")
    assert any(
        "script disposition" in item for item in _replacement_failures(covered_root)
    )


@pytest.mark.parametrize(
    ("command", "prompt", "expected"),
    [
        ("opsx/apply", "kit-not-a-prompt", "missing native prompt replacement"),
        ("invented/command", "kit-spec-apply", "names no original command"),
    ],
)
def test_prompt_file_mapping_must_name_real_commands_and_prompts(
    covered_root: Path, command: str, prompt: str, expected: str
) -> None:
    """A recorded native command replacement must exist and trace to an original."""
    path = covered_root / ".agents/agentic-setup/coverage.json"
    coverage = json.loads(path.read_text(encoding="utf-8"))
    coverage["prompt_files"][command] = prompt
    path.write_text(json.dumps(coverage), encoding="utf-8")

    assert any(expected in item for item in _replacement_failures(covered_root))


def test_deleted_prompt_breaks_its_recorded_replacement(covered_root: Path) -> None:
    """Removing a delivered prompt cannot leave its coverage promise green."""
    (covered_root / "packages/workflows/.apm/prompts/kit-spec-apply.prompt.md").unlink()

    assert any("kit-spec-apply" in item for item in _replacement_failures(covered_root))
