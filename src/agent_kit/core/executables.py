"""Pure checks for the hook and MCP declarations a source bundle may ship.

Both are executable capabilities. The schemas are closed: anything not named here
is rejected, so a bundle cannot gain a new launcher, option or credential path
without a reviewed change to this module.
"""

from collections.abc import Iterable
from enum import StrEnum, auto, unique
import json
from pathlib import PurePosixPath
import re
from typing import Final, TypeGuard
from urllib.parse import urlsplit

from agent_kit.core.errors import DuplicateJSONFieldError
from agent_kit.core.guards import (
    JSONObject,
    is_int,
    is_json_object,
    is_str_list,
    unique_json_object,
)

_SHA256_HEX_DIGITS = 64
SHA256_HEX_PATTERN: Final[str] = rf"[0-9a-f]{{{_SHA256_HEX_DIGITS}}}"


@unique
class MCPTransport(StrEnum):
    """Transports a bundle may declare for an MCP server."""

    HTTP = auto()
    STDIO = auto()


@unique
class MCPLauncher(StrEnum):
    """Commands that may launch a local stdio MCP server."""

    BUNX = auto()
    DOCKER = auto()


_MCP_FIELDS = frozenset(
    {"name", "registry", "transport", "url", "command", "args", "headers"}
)
_SECURE_SCHEME = "https"
_LOOPBACK_SCHEME = "http"
_LOOPBACK_HOSTS = frozenset({"localhost", "127.0.0.1"})
_HEADER_NAME = re.compile(r"X-MCP-[A-Za-z0-9-]+\Z")
_MAX_HEADER_VALUE_CHARS = 128
_MAX_PLAIN_ARGUMENT_CHARS = 200
_HEADER_VALUE = re.compile(rf"[A-Za-z0-9_,.-]{{1,{_MAX_HEADER_VALUE_CHARS}}}\Z")
_PLAIN_ARGUMENT = re.compile(
    rf"[A-Za-z0-9_@./:=,+-]{{1,{_MAX_PLAIN_ARGUMENT_CHARS}}}\Z"
)
_PACKAGE = re.compile(r"(?:@[a-z0-9][a-z0-9-]*/)?[a-z0-9][a-z0-9._-]*@\d+\.\d+\.\d+\Z")
_IMAGE = re.compile(
    rf"[a-z0-9][a-z0-9./_-]*:[A-Za-z0-9._-]+@sha256:{SHA256_HEX_PATTERN}\Z"
)
_HOOK_EVENTS = frozenset({"preToolUse"})
_HOOK_SCHEMA_VERSION = 1
_HOOK_FIELDS = frozenset({"type", "bash", "powershell", "timeoutSec", "onFailure"})
# Copilot and APM default an absent ``type`` to command; only that type may be set.
_HOOK_TYPE = "command"
# Claude Code 2.1.295+ blocks the action when a hook cannot run; "continue" is
# the host default for a failing hook, so only the fail-closed value is useful.
_HOOK_FAILURE_POLICY = "block"
# Bare ``python``/``python3`` can resolve on Windows to a pyenv-win shim slower than
# the hook timeout or to the Microsoft Store alias that exits 9009; a fail-closed
# hook then blocks every tool call. Each launcher skips both, falls back to the
# bare name, and ends with the ``./scripts`` path that APM relocates per runtime.
# Under a POSIX ``sh`` without ``type -P`` the lookup yields an error line, which
# the ``-x`` test discards in favour of the bare name.
BASH_HOOK_LAUNCHER: Final[str] = (
    "py=$(type -aP python3 python | grep -v -i -e pyenv-win -e /WindowsApps/"
    ' | head -n 1); [ -x "$py" ] || py=python3; "$py" '
)
POWERSHELL_HOOK_LAUNCHER: Final[str] = (
    "$py = Get-Command python.exe, python3.exe -CommandType Application"
    " -ErrorAction Ignore | Where-Object Source -NotMatch 'pyenv-win|WindowsApps'"
    " | Select-Object -First 1 -ExpandProperty Source;"
    " if (-not $py) { $py = 'python' }; & $py "
)
_SCRIPT_PATH = r"\./scripts/(?P<script>[a-z][a-z0-9_]*\.py)\Z"
_BASH_COMMAND = re.compile(re.escape(BASH_HOOK_LAUNCHER) + _SCRIPT_PATH)
_POWERSHELL_COMMAND = re.compile(re.escape(POWERSHELL_HOOK_LAUNCHER) + _SCRIPT_PATH)
_MAX_HOOK_TIMEOUT_SECONDS = 30
_SCRIPT_SUFFIXES = frozenset({".py", ".policy"})


def mcp_issues(entries: object, *, allowed: Iterable[str]) -> list[str]:
    """Report every defect in a bundle's ``dependencies.mcp`` list.

    Args:
        entries (object): Decoded ``dependencies.mcp`` value.
        allowed (Iterable[str]): Policy-approved server names.

    Returns:
        list[str]: Safe validation messages in declaration order, followed by any
        duplicate-name finding. Empty when valid; declared values are never echoed.
    """
    if not isinstance(entries, list) or not entries:
        return ["mcp must be a non-empty list of server declarations"]
    permitted = frozenset(allowed)
    issues = [
        issue
        for index, entry in enumerate(entries)
        for issue in _entry_issues(entry, f"mcp[{index}]", permitted)
    ]
    names = [
        entry["name"]
        for entry in entries
        if isinstance(entry, dict) and isinstance(entry.get("name"), str)
    ]
    if len(names) != len(set(names)):
        issues.append("mcp server names must be unique")
    return issues


def _entry_issues(entry: object, label: str, permitted: frozenset[str]) -> list[str]:
    """Report closed-schema MCP violations without echoing declared values."""
    if not isinstance(entry, dict):
        return [f"{label} must be an object"]
    issues = [
        f"{label} has an unknown field"
        for key in sorted(entry.keys() - _MCP_FIELDS, key=str)
    ]
    name = entry.get("name")
    if not isinstance(name, str) or name not in permitted:
        issues.append(f"{label}.name is not a policy-approved server")
    if entry.get("registry") is not False:
        issues.append(f"{label}.registry must be false; servers are declared in place")
    transport = entry.get("transport")
    if transport == MCPTransport.HTTP:
        issues.extend(_http_issues(entry, label))
    elif transport == MCPTransport.STDIO:
        issues.extend(_stdio_issues(entry, label))
    else:
        issues.append(f"{label}.transport must be {' or '.join(MCPTransport)}")
    return issues


def _http_issues(entry: dict[object, object], label: str) -> list[str]:
    """Validate HTTP-only fields, URL restrictions and approved headers."""
    issues = [
        f"{label}.{key} is not allowed for an http server"
        for key in ("command", "args")
        if key in entry
    ]
    issues.extend(_url_issues(entry.get("url"), label))
    issues.extend(_header_issues(entry.get("headers", {}), label))
    return issues


def _url_issues(url: object, label: str) -> list[str]:
    """Require HTTPS, or loopback HTTP, without credentials or query data."""
    if not isinstance(url, str):
        return [f"{label}.url must be text"]
    try:
        parts = urlsplit(url)
        hostname = parts.hostname
        port = parts.port
    except ValueError:
        return [f"{label}.url is not a valid URL"]
    issues: list[str] = []
    loopback = parts.scheme == _LOOPBACK_SCHEME and hostname in _LOOPBACK_HOSTS
    if parts.scheme != _SECURE_SCHEME and not loopback:
        issues.append(f"{label}.url must use https, or http only for localhost")
    addressable = bool(hostname) and port != 0
    has_whitespace = any(character.isspace() for character in url)
    if not addressable or has_whitespace:
        issues.append(f"{label}.url must name a valid host and port")
    has_credentials = bool(parts.username or parts.password)
    has_request_data = bool(parts.query or parts.fragment)
    if has_credentials or has_request_data:
        issues.append(f"{label}.url must not carry credentials, a query or a fragment")
    return issues


def _header_issues(headers: object, label: str) -> list[str]:
    """Allow only ``X-MCP-*`` options; credentials are never declared in source.

    Args:
        headers (object): Decoded ``headers`` value.
        label (str): Safe location prefix for messages.

    Returns:
        list[str]: Safe messages; empty when every header is acceptable.
    """
    if not isinstance(headers, dict):
        return [f"{label}.headers must be an object"]
    issues: list[str] = []
    for name, value in headers.items():
        if not isinstance(name, str) or _HEADER_NAME.fullmatch(name) is None:
            issues.append(f"{label}.headers may only set X-MCP-* options")
        if not isinstance(value, str) or _HEADER_VALUE.fullmatch(value) is None:
            issues.append(f"{label}.headers values must be short plain text")
    return issues


def _stdio_issues(entry: dict[object, object], label: str) -> list[str]:
    """Validate a locally launched server: a pinned package or a digested image.

    Args:
        entry (dict[object, object]): Declaration whose transport is ``stdio``.
        label (str): Safe location prefix for messages.

    Returns:
        list[str]: Safe messages; empty when the declaration is valid.
    """
    issues = [
        f"{label}.{key} is not allowed for a stdio server"
        for key in ("url", "headers")
        if key in entry
    ]
    command = entry.get("command")
    args = entry.get("args")
    if command not in MCPLauncher:
        issues.append(f"{label}.command must be {' or '.join(MCPLauncher)}")
    if not _plain_arguments(args):
        issues.append(f"{label}.args must be plain arguments and never use latest")
        return issues
    if command == MCPLauncher.BUNX:
        issues.extend(_bunx_issues(args, label))
    elif command == MCPLauncher.DOCKER:
        issues.extend(_docker_issues(args, label))
    return issues


def _plain_arguments(args: object) -> TypeGuard[list[str]]:
    """Check for a non-empty list of shell-inert arguments without ``latest``."""
    return (
        is_str_list(args)
        and bool(args)
        and all(
            _PLAIN_ARGUMENT.fullmatch(item) is not None and "latest" not in item
            for item in args
        )
    )


def _bunx_issues(args: list[str], label: str) -> list[str]:
    """Require ``--bun`` and one exact package version before any server option.

    Args:
        args (list[str]): Validated plain arguments of a ``bunx`` server.
        label (str): Safe location prefix for messages.

    Returns:
        list[str]: One message when the prefix is wrong; empty otherwise.
    """
    match args:
        case ["--bun", package, *_] if _PACKAGE.fullmatch(package):
            return []
        case _:
            return [f"{label}.args must start with --bun and an exact package@version"]


def _docker_issues(args: list[str], label: str) -> list[str]:
    """Require ``run -i --rm`` and an image pinned by digest, with no other options.

    Args:
        args (list[str]): Validated plain arguments of a ``docker`` server.
        label (str): Safe location prefix for messages.

    Returns:
        list[str]: One message when the prefix or image is wrong; empty otherwise.
    """
    match args:
        case ["run", "-i", "--rm", image, *_] if _IMAGE.fullmatch(image):
            return []
        case _:
            return [f"{label}.args must be run -i --rm and an image pinned by sha256"]


def hook_issues(text: str, scripts: Iterable[str]) -> list[str]:
    """Report every defect in one hook registration file.

    Args:
        text (str): Raw JSON text of the hook registration file.
        scripts (Iterable[str]): Script names the bundle ships.

    Returns:
        list[str]: Safe messages in registration order, empty when valid. Script
        references must name files in ``scripts``; declared values are never echoed.
    """
    try:
        data = json.loads(text, object_pairs_hook=unique_json_object)
    except DuplicateJSONFieldError:
        return ["hook file repeats a field"]
    except ValueError:
        return ["hook file is not valid JSON"]
    hooks = _registrations(data)
    if hooks is None:
        return [
            f"hook file must hold version {_HOOK_SCHEMA_VERSION} and a hooks object"
        ]
    available = frozenset(scripts)
    return [
        issue
        for event, entries in hooks.items()
        for issue in _event_issues(event, entries, available)
    ]


def _event_issues(event: str, entries: object, available: frozenset[str]) -> list[str]:
    """Validate the non-empty handler list registered for one supported event."""
    handlers = entries if isinstance(entries, list) else []
    if event not in _HOOK_EVENTS or not handlers:
        return ["hook events must be preToolUse lists"]
    return [
        issue
        for index, entry in enumerate(handlers)
        for issue in _hook_entry_issues(entry, f"{event}[{index}]", available)
    ]


def _registrations(data: object) -> JSONObject | None:
    """Return the non-empty hooks object of a version 1 document, else ``None``."""
    if not is_json_object(data) or set(data) != {"version", "hooks"}:
        return None
    hooks = data["hooks"]
    if data["version"] != _HOOK_SCHEMA_VERSION or not is_int(data["version"]):
        return None
    return hooks if is_json_object(hooks) and hooks else None


def _hook_entry_issues(
    entry: object, label: str, available: frozenset[str]
) -> list[str]:
    """Validate shipped scripts, fixed interpreters and bounded hook execution."""
    if not isinstance(entry, dict):
        return [f"{label} must be an object"]
    issues = [
        f"{label} has an unknown field"
        for key in sorted(entry.keys() - _HOOK_FIELDS, key=str)
    ]
    if entry.get("type", _HOOK_TYPE) != _HOOK_TYPE:
        issues.append(f"{label}.type must be {_HOOK_TYPE} when set")
    for key, pattern in (("bash", _BASH_COMMAND), ("powershell", _POWERSHELL_COMMAND)):
        issues.extend(
            _command_issues(entry.get(key), f"{label}.{key}", pattern, available)
        )
    timeout = entry.get("timeoutSec")
    if not is_int(timeout) or not 1 <= timeout <= _MAX_HOOK_TIMEOUT_SECONDS:
        issues.append(f"{label}.timeoutSec must be 1 to {_MAX_HOOK_TIMEOUT_SECONDS}")
    if entry.get("onFailure", _HOOK_FAILURE_POLICY) != _HOOK_FAILURE_POLICY:
        issues.append(f"{label}.onFailure must be {_HOOK_FAILURE_POLICY} when set")
    return issues


def _command_issues(
    command: object, label: str, pattern: re.Pattern[str], available: frozenset[str]
) -> list[str]:
    """Require the fixed interpreter launcher invoking a script the bundle ships."""
    match = pattern.fullmatch(command) if isinstance(command, str) else None
    if match is None:
        return [f"{label} must run a script from ./scripts with the fixed launcher"]
    if match.group("script") not in available:
        return [f"{label} names a script that the bundle does not ship"]
    return []


def script_issue(name: str) -> str | None:
    """Return why a path beneath ``.apm/hooks/scripts`` is not allowed, if it is not.

    Copilot drops JSON assets nested in hook directories, so runtime configuration
    uses another suffix; only flat ``.py`` and ``.policy`` files are accepted. The
    ``name`` is the path relative to ``.apm/hooks/scripts``.
    """
    path = PurePosixPath(name)
    if path.name != name or path.suffix not in _SCRIPT_SUFFIXES:
        return "hook scripts must be flat .py or .policy files"
    return None
