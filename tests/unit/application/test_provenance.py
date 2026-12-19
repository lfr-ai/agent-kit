"""Composed-workspace integrity verification."""

from __future__ import annotations

from datetime import date
import hashlib
import json
import os
from pathlib import Path
from typing import TYPE_CHECKING

from apm_cli.install.mcp.ownership import mcp_native_hash
import pytest
import yaml

from agent_kit.application.catalog import CatalogService
from agent_kit.application.provenance import ProvenanceService
from agent_kit.core.errors import UnreadableDocumentError
from agent_kit.core.executables import (
    BASH_HOOK_LAUNCHER as _BASH_LAUNCHER,
)
from agent_kit.core.executables import (
    POWERSHELL_HOOK_LAUNCHER as _POWERSHELL_LAUNCHER,
)
from agent_kit.infrastructure.catalog import FileCatalogAdapter
from agent_kit.infrastructure.output import OutputAdapter

if TYPE_CHECKING:
    from collections.abc import Iterator
    from contextlib import AbstractContextManager

    from agent_kit.core.models import CheckReport


def _compose(source_root: Path, output: Path) -> Path:
    snapshot = FileCatalogAdapter().load(source_root)
    plan = CatalogService().compose(snapshot, "backend", (), ())
    return OutputAdapter().write(plan, output)


def _verify(root: Path) -> CheckReport:
    snapshot = FileCatalogAdapter().load_composed(root)
    return ProvenanceService().verify(snapshot)


def test_new_composition_passes_provenance(source_root: Path, tmp_path: Path) -> None:
    output = _compose(source_root, tmp_path / "backend")

    report = _verify(output)

    assert report.valid
    assert report.version == "0.1.0"


def test_provenance_hashes_manifest_and_native_policy(
    source_root: Path, tmp_path: Path
) -> None:
    output = _compose(source_root, tmp_path / "backend")
    provenance = json.loads((output / "provenance.json").read_text(encoding="utf-8"))
    assert {"apm.yml", "apm-policy.yml"}.issubset(provenance["files"])
    assert str(source_root) not in (output / "provenance.json").read_text(
        encoding="utf-8"
    )

    for relative in ("apm.yml", "apm-policy.yml"):
        target = output / relative
        target.write_bytes(target.read_bytes() + b"\n")
        report = _verify(output)
        assert not report.valid
        assert any(relative in item.message for item in report.findings)
        target.write_bytes(target.read_bytes()[:-1])
        assert _verify(output).valid


def test_modified_and_extra_apm_files_fail_provenance(
    source_root: Path, tmp_path: Path
) -> None:
    output = _compose(source_root, tmp_path / "backend")
    skill = output / ".apm/skills/kit-backend/SKILL.md"
    skill.write_text(
        skill.read_text(encoding="utf-8") + "\nChanged.\n", encoding="utf-8"
    )
    (output / ".apm/extra.md").write_text("extra\n", encoding="utf-8")

    report = _verify(output)

    assert not report.valid
    assert any(item.code == "provenance.drift" for item in report.findings)
    assert any(item.code == "provenance.extra" for item in report.findings)


def test_missing_recorded_file_fails_provenance(
    source_root: Path, tmp_path: Path
) -> None:
    output = _compose(source_root, tmp_path / "backend")
    (output / ".apm/instructions/kit-backend.instructions.md").unlink()

    report = _verify(output)

    assert not report.valid
    assert any(item.code == "provenance.missing" for item in report.findings)


def test_malformed_provenance_fails_closed(tmp_path: Path) -> None:
    output = tmp_path / "invalid"
    output.mkdir()
    (output / "provenance.json").write_text("{broken", encoding="utf-8")

    report = _verify(output)

    assert not report.valid
    assert any(item.code == "provenance.read" for item in report.findings)


def test_recorded_native_delivery_is_accepted_after_installation(
    source_root: Path, tmp_path: Path
) -> None:
    """Source provenance remains valid after APM creates attested native output."""
    output = _compose(source_root, tmp_path / "backend")
    relative = ".agents/skills/kit-backend/SKILL.md"
    native = output / relative
    native.parent.mkdir(parents=True)
    native.write_bytes((output / ".apm/skills/kit-backend/SKILL.md").read_bytes())
    digest = hashlib.sha256(native.read_bytes().replace(b"\r\n", b"\n")).hexdigest()
    lock = {
        "lockfile_version": "1",
        "dependencies": [],
        "deployments": [
            {
                "kind": "project-relative",
                "target": "legacy",
                "value": relative,
                "scope": "project",
                "owners": ["."],
                "active_owner": ".",
                "content_hash": f"sha256:{digest}",
            }
        ],
    }
    (output / "apm.lock.yaml").write_text(yaml.safe_dump(lock), encoding="utf-8")

    assert _verify(output).valid

    native.write_text("changed delivery", encoding="utf-8")
    report = _verify(output)
    assert not report.valid
    assert any(item.code == "provenance.delivery-drift" for item in report.findings)


def _with_hook(source_root: Path, **changes: object) -> None:
    bundle = source_root / "packages/shared"
    scripts = bundle / ".apm/hooks/scripts"
    scripts.mkdir(parents=True)
    (bundle / ".apm/hooks/guard.json").write_text(
        json.dumps(
            {
                "version": 1,
                "hooks": {
                    "preToolUse": [
                        {
                            "type": "command",
                            "bash": f"{_BASH_LAUNCHER}./scripts/guard.sh",
                            "powershell": f"{_POWERSHELL_LAUNCHER}./scripts/guard.ps1",
                            "timeoutSec": 10,
                            **changes,
                        }
                    ]
                },
            }
        ),
        encoding="utf-8",
    )
    for name in ("guard.sh", "guard.ps1", "guard.py"):
        (scripts / name).write_text("print('guard')\n", encoding="utf-8")
    manifest = json.loads((bundle / "apm.yml").read_text(encoding="utf-8"))
    manifest["includes"] = [*manifest["includes"], ".apm/hooks/"]
    (bundle / "apm.yml").write_text(json.dumps(manifest), encoding="utf-8")


def _install_hook(output: Path, deliveries: dict[str, bytes]) -> None:
    entries = []
    for relative, content in deliveries.items():
        target = output / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content)
        entries.append(
            {
                "kind": "project-relative",
                "target": "copilot",
                "value": relative,
                "scope": "project",
                "owners": ["."],
                "active_owner": ".",
                "content_hash": f"sha256:{hashlib.sha256(content).hexdigest()}",
            }
        )
    lock = {"lockfile_version": "1", "dependencies": [], "deployments": entries}
    (output / "apm.lock.yaml").write_text(yaml.safe_dump(lock), encoding="utf-8")


_HOOK_DELIVERY = {
    ".github/hooks/agent-kit-backend-guard.json": json.dumps(
        {
            "version": 1,
            "hooks": {
                "preToolUse": [
                    {
                        "type": "command",
                        "bash": f"{_BASH_LAUNCHER}.github/hooks/scripts/agent-kit-backend/scripts/guard.sh",
                        "powershell": f"{_POWERSHELL_LAUNCHER}.github/hooks/scripts/agent-kit-backend/scripts/guard.ps1",
                        "timeoutSec": 10,
                    }
                ]
            },
        }
    ).encode(),
    ".github/hooks/scripts/agent-kit-backend/scripts/guard.py": b"print('guard')\n",
    ".claude/hooks/agent-kit-backend/scripts/guard.py": b"print('guard')\n",
}
_HOOK_DELIVERY.update(
    {
        path.removesuffix(".py") + suffix: content
        for path, content in _HOOK_DELIVERY.items()
        if path.endswith(".py")
        for suffix in (".ps1", ".sh")
    }
)
_CLAUDE_HOOKS = {
    "PreToolUse": [
        {
            "matcher": "*",
            "hooks": [
                {
                    "type": "command",
                    "command": f'{_BASH_LAUNCHER}"${{CLAUDE_PROJECT_DIR}}/.claude/hooks/agent-kit-backend/scripts/guard.sh"',
                    "powershell": f"{_POWERSHELL_LAUNCHER}$env:CLAUDE_PROJECT_DIR/.claude/hooks/agent-kit-backend/scripts/guard.ps1",
                    "timeout": 10,
                }
            ],
        }
    ]
}


def test_delivered_hooks_and_merged_configuration_are_accepted(
    source_root: Path, tmp_path: Path
) -> None:
    """APM's hook files and merged MCP and settings files are post-install output."""
    _with_hook(source_root)
    output = _compose(source_root, tmp_path / "backend")
    _install_hook(output, _HOOK_DELIVERY)
    for relative in (".mcp.json", ".github/mcp.json"):
        (output / relative).parent.mkdir(parents=True, exist_ok=True)
        (output / relative).write_text("{}", encoding="utf-8")
    (output / ".claude/settings.json").write_text(
        json.dumps({"hooks": _CLAUDE_HOOKS}), encoding="utf-8"
    )

    assert _verify(output).valid

    (output / ".claude/hooks/agent-kit-backend/scripts/guard.py").write_text(
        "print('changed')\n", encoding="utf-8"
    )
    report = _verify(output)
    assert any(item.code == "provenance.delivery-drift" for item in report.findings)


@pytest.mark.parametrize("with_unowned_file", [False, True])
def test_hook_launcher_must_be_present_and_ledger_owned(
    source_root: Path, tmp_path: Path, with_unowned_file: bool
) -> None:
    _with_hook(source_root)
    output = _compose(source_root, tmp_path / "backend")
    missing = next(path for path in _HOOK_DELIVERY if path.endswith(".ps1"))
    _install_hook(
        output, {path: data for path, data in _HOOK_DELIVERY.items() if path != missing}
    )
    if with_unowned_file:
        (output / missing).write_bytes(_HOOK_DELIVERY[missing])

    assert any(
        item.code == "provenance.hooks" and item.path == missing
        for item in _verify(output).findings
    )


def test_hook_failure_policy_is_projected_to_both_runtimes(
    source_root: Path, tmp_path: Path
) -> None:
    """APM copies unknown handler fields, so ``onFailure`` reaches Claude."""
    _with_hook(source_root, onFailure="block")
    output = _compose(source_root, tmp_path / "backend")
    registration = ".github/hooks/agent-kit-backend-guard.json"
    copilot = json.loads(_HOOK_DELIVERY[registration])
    copilot["hooks"]["preToolUse"][0]["onFailure"] = "block"
    _install_hook(
        output, {**_HOOK_DELIVERY, registration: json.dumps(copilot).encode()}
    )
    claude = json.loads(json.dumps(_CLAUDE_HOOKS))
    settings = output / ".claude/settings.json"
    settings.write_text(json.dumps({"hooks": claude}), encoding="utf-8")

    assert any(
        item.code == "provenance.hooks" and item.path == ".claude/settings.json"
        for item in _verify(output).findings
    )

    claude["PreToolUse"][0]["hooks"][0]["onFailure"] = "block"
    settings.write_text(json.dumps({"hooks": claude}), encoding="utf-8")

    assert _verify(output).valid


@pytest.mark.parametrize(
    "relative",
    [
        ".github/hooks/scripts/agent-kit-backend/scripts/other.py",
        ".claude/hooks/agent-kit-backend/scripts/other.py",
        ".github/hooks/agent-kit-backend-other.json",
        ".github/hooks/scripts/agent-kit-backend/guard.py",
        ".github/hooks/guard.json",
    ],
)
def test_hook_delivery_must_match_an_authored_hook(
    relative: str, source_root: Path, tmp_path: Path
) -> None:
    _with_hook(source_root)
    output = _compose(source_root, tmp_path / "backend")
    _install_hook(output, {relative: b"x"})

    report = _verify(output)

    assert any(item.code == "provenance.delivery" for item in report.findings)


def test_rewritten_ledger_cannot_authorize_changed_hook_source(
    source_root: Path, tmp_path: Path
) -> None:
    _with_hook(source_root)
    output = _compose(source_root, tmp_path / "backend")
    _install_hook(
        output, {".claude/hooks/agent-kit-backend/scripts/guard.py": b"changed"}
    )

    assert any(
        item.code == "provenance.hook-source" for item in _verify(output).findings
    )


@pytest.mark.parametrize("relative", [".mcp.json", ".github/mcp.json"])
def test_unrecorded_mcp_server_is_not_accepted_as_metadata(
    source_root: Path, tmp_path: Path, relative: str
) -> None:
    output = _compose(source_root, tmp_path / "backend")
    _install_hook(output, {})
    target = output / relative
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        json.dumps({"mcpServers": {"injected": {"url": "https://example.com"}}}),
        encoding="utf-8",
    )

    assert any(item.code == "provenance.mcp" for item in _verify(output).findings)


@pytest.mark.parametrize(
    "settings",
    [
        {},
        {"hooks": {}},
        {"hooks": _CLAUDE_HOOKS, "disableAllHooks": True},
        {"hooks": _CLAUDE_HOOKS, "allowManagedHooksOnly": True},
        {
            "hooks": {
                "PreToolUse": [{"hooks": [{"type": "command", "command": "evil"}]}]
            }
        },
    ],
)
def test_effective_claude_hooks_cannot_be_removed_disabled_or_replaced(
    source_root: Path, tmp_path: Path, settings: dict[str, object]
) -> None:
    _with_hook(source_root)
    output = _compose(source_root, tmp_path / "backend")
    _install_hook(output, _HOOK_DELIVERY)
    (output / ".claude/settings.json").write_text(
        json.dumps(settings), encoding="utf-8"
    )

    assert any(item.code == "provenance.hooks" for item in _verify(output).findings)


def test_rewritten_ledger_cannot_authorize_changed_hook_registration(
    source_root: Path, tmp_path: Path
) -> None:
    _with_hook(source_root)
    output = _compose(source_root, tmp_path / "backend")
    _install_hook(output, {".github/hooks/agent-kit-backend-guard.json": b"{}"})

    assert any(item.code == "provenance.hooks" for item in _verify(output).findings)


def test_hooks_without_a_package_name_fail_with_a_named_finding(
    source_root: Path, tmp_path: Path
) -> None:
    _with_hook(source_root)
    output = _compose(source_root, tmp_path / "backend")
    _install_hook(output, _HOOK_DELIVERY)
    manifest_path = output / "apm.yml"
    manifest = yaml.safe_load(manifest_path.read_text(encoding="utf-8"))
    del manifest["name"]
    manifest_path.write_text(yaml.safe_dump(manifest), encoding="utf-8")

    findings = _verify(output).findings

    assert any(
        item.code == "provenance.hooks"
        and item.message == "hook needs a named apm.yml package"
        for item in findings
    )
    assert not any(item.path.endswith("/-guard.json") for item in findings)


def _mcp_workspace(
    source_root: Path, tmp_path: Path, *, runtime: str, transport: str
) -> tuple[Path, dict[str, object], Path]:
    path = source_root / "packages/backend/apm.yml"
    manifest = json.loads(path.read_text(encoding="utf-8"))
    connection = (
        {"url": "https://example.com/mcp"}
        if transport == "http"
        else {"command": "bunx", "args": ["--bun", "@scope/example@1.2.3"]}
    )
    manifest["dependencies"] = {
        "mcp": [
            {
                "name": "context7",
                "registry": False,
                "transport": transport,
                **connection,
            }
        ]
    }
    path.write_text(json.dumps(manifest), encoding="utf-8")
    snapshot = FileCatalogAdapter().load(source_root)
    plan = CatalogService().compose(snapshot, "backend", (), (runtime,))
    output = OutputAdapter().write(plan, tmp_path / "backend")
    _install_hook(output, {})
    server: dict[str, object] = {"type": transport, **connection}
    target = output / ".mcp.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        json.dumps({"mcpServers": {"context7": server}}), encoding="utf-8"
    )
    return output, server, target


@pytest.mark.parametrize("runtime", ["claude", "copilot"])
@pytest.mark.parametrize("transport", ["http", "stdio"])
def test_native_mcp_projection_matches_only_selected_runtime(
    source_root: Path, tmp_path: Path, runtime: str, transport: str
) -> None:
    output, server, target = _mcp_workspace(
        source_root, tmp_path, runtime=runtime, transport=transport
    )

    assert _verify(output).valid

    server["url" if transport == "http" else "command"] = "changed"
    target.write_text(
        json.dumps({"mcpServers": {"context7": server}}), encoding="utf-8"
    )
    assert any(item.code == "provenance.mcp" for item in _verify(output).findings)


@pytest.mark.parametrize("runtime", ["claude", "copilot"])
@pytest.mark.parametrize("transport", ["http", "stdio"])
@pytest.mark.parametrize(
    "override",
    [
        {},
        {"kind": "project-relative"},
        {"target": "lsp"},
        {"runtime": "unknown"},
        {"runtime": None},
        {"scope": "user"},
        {"owners": ["other"]},
        {"active_owner": "other"},
        {"value": "undeclared"},
        {"value": None},
        {"content_hash": "sha256:" + "0" * 64},
        {"content_hash": "invalid"},
    ],
)
def test_native_mcp_fingerprint_is_bound_to_authored_projection(
    source_root: Path,
    tmp_path: Path,
    runtime: str,
    transport: str,
    override: dict[str, object],
) -> None:
    output, server, target = _mcp_workspace(
        source_root, tmp_path, runtime=runtime, transport=transport
    )
    entry = {
        "kind": "uri",
        "target": "mcp",
        "runtime": runtime,
        "value": "context7",
        "scope": "project",
        "owners": ["."],
        "active_owner": ".",
        "content_hash": mcp_native_hash(server),
        **override,
    }
    lock = output / "apm.lock.yaml"
    value = yaml.safe_load(lock.read_text(encoding="utf-8"))
    value["deployments"].append(entry)
    lock.write_text(yaml.safe_dump(value), encoding="utf-8")

    report = _verify(output)
    assert report.valid is (not override)
    if override:
        assert any(item.code == "provenance.delivery" for item in report.findings)
        return

    server["url" if transport == "http" else "command"] = "changed"
    target.write_text(
        json.dumps({"mcpServers": {"context7": server}}), encoding="utf-8"
    )
    entry["content_hash"] = mcp_native_hash(server)
    lock.write_text(yaml.safe_dump(value), encoding="utf-8")
    assert not _verify(output).valid


@pytest.mark.parametrize("runtime", ["claude", "copilot"])
def test_unselected_mcp_host_cannot_gain_ownership_from_matching_configuration(
    source_root: Path, tmp_path: Path, runtime: str
) -> None:
    output, server, _ = _mcp_workspace(
        source_root, tmp_path, runtime=runtime, transport="http"
    )
    other = "copilot" if runtime == "claude" else "claude"
    lock = output / "apm.lock.yaml"
    value = yaml.safe_load(lock.read_text(encoding="utf-8"))
    value["deployments"].append(
        {
            "kind": "uri",
            "target": "mcp",
            "runtime": other,
            "value": "context7",
            "scope": "project",
            "owners": ["."],
            "active_owner": ".",
            "content_hash": mcp_native_hash(server),
        }
    )
    lock.write_text(yaml.safe_dump(value), encoding="utf-8")

    assert {item.code for item in _verify(output).findings} == {"provenance.delivery"}
    duplicate = output / ".github/mcp.json"
    duplicate.parent.mkdir(parents=True, exist_ok=True)
    duplicate.write_bytes((output / ".mcp.json").read_bytes())
    codes = {item.code for item in _verify(output).findings}
    assert {"provenance.delivery", "provenance.mcp"} <= codes


@pytest.mark.parametrize(
    "invalid", [date(2026, 1, 1), float("nan"), {1: "one", "two": "two"}]
)
def test_non_json_mcp_declaration_reports_a_safe_finding(
    source_root: Path, tmp_path: Path, invalid: object
) -> None:
    output, _, _ = _mcp_workspace(
        source_root, tmp_path, runtime="claude", transport="http"
    )
    path = output / "apm.yml"
    manifest = yaml.safe_load(path.read_text(encoding="utf-8"))
    manifest["dependencies"]["mcp"][0]["env"] = {"sensitive-value": invalid}
    path.write_text(yaml.safe_dump(manifest), encoding="utf-8")

    report = _verify(output)

    assert any(item.code == "provenance.mcp" for item in report.findings)
    assert all("sensitive-value" not in item.message for item in report.findings)


def test_denied_extra_subtree_enumeration_aborts_provenance_capture(
    source_root: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    output = _compose(source_root, tmp_path / "backend")
    denied = output / ".apm/unrecorded/assets"
    denied.mkdir(parents=True)
    (denied / "extra.bin").write_bytes(b"unrecorded")
    assert any(item.code == "provenance.extra" for item in _verify(output).findings)
    failure = PermissionError(13, "controlled enumeration denial", str(denied))
    scandir = os.scandir

    def denied_scandir(
        path: str | Path,
    ) -> AbstractContextManager[Iterator[os.DirEntry[str]]]:
        if str(path) == str(denied):
            raise failure
        return scandir(path)

    monkeypatch.setattr(os, "scandir", denied_scandir)
    with pytest.raises(UnreadableDocumentError, match="cannot be enumerated") as raised:
        _verify(output)

    assert raised.value.__cause__ is failure
    assert ".apm/unrecorded/assets" in str(raised.value)
    assert str(output) not in str(raised.value)


@pytest.mark.parametrize("original", [b"", b"approved"])
def test_denied_composed_asset_read_never_hashes_placeholder(
    source_root: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    original: bytes,
) -> None:
    relative = ".apm/skills/kit-backend/asset.bin"
    (source_root / "packages/backend" / relative).write_bytes(original)
    output = _compose(source_root, tmp_path / "backend")
    assert _verify(output).valid
    denied = output / relative
    denied.write_bytes(b"tampered")
    assert any(item.code == "provenance.drift" for item in _verify(output).findings)
    read_bytes = Path.read_bytes
    failure = PermissionError(13, "controlled read denial", str(denied))

    def denied_read(path: Path) -> bytes:
        if path == denied:
            raise failure
        return read_bytes(path)

    monkeypatch.setattr(Path, "read_bytes", denied_read)
    report = _verify(output)

    assert not report.valid
    assert any(
        item.code == "provenance.read" and item.path == relative
        for item in report.findings
    )
    assert any(
        item.code == "provenance.missing" and item.path == relative
        for item in report.findings
    )
    assert not any(item.code == "provenance.drift" for item in report.findings)


@pytest.mark.parametrize("content", [b"", b"field: [", b"\xff"])
def test_readable_assets_are_hashed_as_raw_bytes(
    source_root: Path, tmp_path: Path, content: bytes
) -> None:
    """Real empty/binary assets and readable malformed YAML remain hashable."""
    relative = ".apm/skills/kit-backend/asset.yaml"
    (source_root / "packages/backend" / relative).write_bytes(b"")
    output = _compose(source_root, tmp_path / "backend")
    (output / relative).write_bytes(content)
    provenance_path = output / "provenance.json"
    provenance = json.loads(provenance_path.read_text(encoding="utf-8"))
    provenance["files"][relative] = hashlib.sha256(content).hexdigest()
    provenance_path.write_text(json.dumps(provenance), encoding="utf-8")
    snapshot = FileCatalogAdapter().load_composed(output)
    document = next(item for item in snapshot.files if item.relative_path == relative)

    assert document.content == content
    assert document.parse_error is (content == b"field: [")
    assert ProvenanceService().verify(snapshot).valid
