# /// script
# requires-python = ">=3.13"
# dependencies = []
# ///
"""Check committed VS Code Copilot defaults without changing editor settings."""

import argparse
import json
import pathlib
import sys
from typing import Never

_CHAT_CONFIGURATION = "chat.defaultConfiguration"
_AUTO_REPLY = "chat.autoReply"
_MODE = "interactive"


def interaction_failures(settings: object) -> list[str]:
    """Report unattended Copilot defaults in a parsed settings object."""
    if not isinstance(settings, dict):
        return ["VS Code settings must be a JSON object."]
    failures: list[str] = []
    configuration = settings.get(_CHAT_CONFIGURATION)
    if not isinstance(configuration, dict) or configuration.get("mode") != _MODE:
        failures.append(
            f"Set VS Code '{_CHAT_CONFIGURATION}' to an object with "
            f"'mode': '{_MODE}'; preserve existing approvals."
        )
    if settings.get(_AUTO_REPLY) is not False:
        failures.append(
            f"Set VS Code '{_AUTO_REPLY}' to false for interactive questions."
        )
    failures.extend(
        f"Remove dotted VS Code key '{key}'; use the '{_CHAT_CONFIGURATION}' object."
        for key in settings
        if isinstance(key, str) and key.startswith(f"{_CHAT_CONFIGURATION}.")
    )
    return failures


class _InvalidSettingError(ValueError):
    """Reject settings outside strict JSON."""


def _unique_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    document: dict[str, object] = {}
    for key, value in pairs:
        if key in document:
            msg = "Duplicate JSON object key; resolve the duplicate before checking."
            raise _InvalidSettingError(msg)
        document[key] = value
    return document


def _invalid_constant(token: str) -> Never:
    msg = f"{token} is not a JSON value."
    raise _InvalidSettingError(msg)


def parse_settings(text: str) -> object:
    """Decode strict JSON without ambiguous keys or nonstandard constants."""
    return json.loads(
        text, object_pairs_hook=_unique_object, parse_constant=_invalid_constant
    )


def _self_test() -> int:
    settings = {_CHAT_CONFIGURATION: {"mode": _MODE}, _AUTO_REPLY: False}
    if interaction_failures(parse_settings(json.dumps(settings))):
        sys.stderr.write("Self-test failed: interactive settings were rejected.\n")
        return 1
    settings[_AUTO_REPLY] = True
    if not interaction_failures(parse_settings(json.dumps(settings))):
        sys.stderr.write("Self-test failed: unattended settings were accepted.\n")
        return 1
    sys.stdout.write("Copilot settings checker self-test passed.\n")
    return 0


def main() -> int:
    """Check one strict-JSON settings file and return a nonzero status on drift."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "settings",
        nargs="?",
        type=pathlib.Path,
        default=pathlib.Path(".vscode/settings.json"),
        help="Strict JSON: .vscode/settings.json (default) or a .code-workspace file",
    )
    parser.add_argument("--self-test", action="store_true", help="Run offline checks")
    args = parser.parse_args()
    if args.self_test:
        return _self_test()
    path: pathlib.Path = args.settings
    try:
        document = parse_settings(path.read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeError, json.JSONDecodeError, _InvalidSettingError) as exc:
        sys.stderr.write(f"{path}: could not read strict JSON settings: {exc}\n")
        return 1
    if path.suffix == ".code-workspace" and isinstance(document, dict):
        document = document.get("settings")
    failures = interaction_failures(document)
    for failure in failures:
        sys.stderr.write(f"{path}: {failure}\n")
    return int(bool(failures))


if __name__ == "__main__":
    sys.exit(main())
