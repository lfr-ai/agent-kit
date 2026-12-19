"""Project authored MCP declarations and compare installed MCP configuration."""

from __future__ import annotations

import hashlib
import json
from typing import TYPE_CHECKING

from agent_kit.application.findings import add_finding
from agent_kit.application.provenance.hashes import DIGEST_PREFIX
from agent_kit.application.provenance.workspace import json_value, selected_targets
from agent_kit.core.guards import is_json_object
from agent_kit.core.primitives import NativeRuntime

if TYPE_CHECKING:
    from agent_kit.core.guards import JSONObject
    from agent_kit.core.models import ComposedSnapshot, Finding


def _mcp_projection(entries: object) -> JSONObject:
    """Return name-keyed native server entries for ``dependencies.mcp``.

    Copilot and Claude Code share the project ``.mcp.json`` and one entry shape.
    Non-list declarations yield no entries; skip entries without a string name.
    """
    result: JSONObject = {}
    if not isinstance(entries, list):
        return result
    for entry in entries:
        if not is_json_object(entry) or not isinstance(entry.get("name"), str):
            continue
        server = {
            key: value
            for key, value in entry.items()
            if key not in {"name", "registry", "transport"}
        }
        server["type"] = entry.get("transport")
        result[str(entry["name"])] = server
    return result


def mcp_configurations(snapshot: ComposedSnapshot) -> dict[str, JSONObject]:
    """Project authored MCP declarations only for explicitly selected runtimes."""
    manifest = next(
        (item for item in snapshot.files if item.relative_path == "apm.yml"), None
    )
    value = manifest.yaml_value if manifest is not None else None
    dependencies = value.get("dependencies") if is_json_object(value) else None
    entries = dependencies.get("mcp") if is_json_object(dependencies) else None
    selected = selected_targets(value)
    projection = _mcp_projection(entries)
    return {runtime: projection for runtime in NativeRuntime if runtime in selected}


def mcp_fingerprints(
    snapshot: ComposedSnapshot, findings: list[Finding]
) -> dict[tuple[str, str], str]:
    """Bind MCP URI hashes to canonical JSON of the authored native projection."""
    fingerprints: dict[tuple[str, str], str] = {}
    for runtime, servers in mcp_configurations(snapshot).items():
        for name, server in servers.items():
            try:
                encoded = json.dumps(
                    server, sort_keys=True, separators=(",", ":"), allow_nan=False
                )
            except (TypeError, ValueError, RecursionError):
                add_finding(
                    findings,
                    "provenance.mcp",
                    f"authored MCP configuration for {runtime} is not valid JSON",
                    "apm.yml",
                )
                continue
            fingerprints[runtime, name] = (
                DIGEST_PREFIX + hashlib.sha256(encoded.encode("utf-8")).hexdigest()
            )
    return fingerprints


def check_mcp_configuration(
    snapshot: ComposedSnapshot, findings: list[Finding]
) -> None:
    """Require installed MCP definitions to match the authored package manifest."""
    documents = {item.relative_path: item for item in snapshot.files}
    if "apm.lock.yaml" not in documents:
        return
    shared = next(iter(mcp_configurations(snapshot).values()), {})
    # APM no longer writes .github/mcp.json, but Copilot CLI still reads it.
    for relative, expected in ((".mcp.json", shared), (".github/mcp.json", {})):
        document = documents.get(relative)
        if document is None and not expected:
            continue
        actual = json_value(document)
        servers = actual.get("mcpServers", {}) if is_json_object(actual) else None
        if servers != expected or (
            is_json_object(actual) and set(actual) - {"mcpServers"}
        ):
            add_finding(
                findings,
                "provenance.mcp",
                "installed MCP configuration differs from the authored manifest",
                relative,
            )
