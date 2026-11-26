"""Expected-input error handling at the native projection CLI boundary."""

from pathlib import Path
import sys

import pytest

from agent_kit.core.errors import InputTypeError
from scripts import render_native


def test_main_reports_input_type_error_as_a_nonzero_diagnostic(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Known decoded-input type failures remain CLI diagnostics, not tracebacks."""
    monkeypatch.setattr(sys, "argv", ["render-native"])

    def invalid_input(_root: object) -> list[str]:
        raise InputTypeError(location="native selection.profile", expected="a string")

    monkeypatch.setattr(render_native, "check", invalid_input)

    assert render_native.main() == 1
    assert (
        capsys.readouterr().err.strip() == "native selection.profile must be a string"
    )


def test_main_does_not_swallow_unexpected_type_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Programmer TypeErrors still surface rather than becoming input diagnostics."""
    monkeypatch.setattr(sys, "argv", ["render-native"])
    failure = TypeError()

    def programmer_error(_root: object) -> list[str]:
        raise failure

    monkeypatch.setattr(render_native, "check", programmer_error)

    with pytest.raises(TypeError) as error:
        render_native.main()
    assert error.value is failure


@pytest.mark.parametrize(
    "content",
    [
        pytest.param('{"schema_version": 1}', id="no-profile"),
        pytest.param('{"schema_version": 1, "profile": "x", "extra": 1}', id="extra"),
        pytest.param('{"schema_version": 1, "profile": 1}', id="numeric-profile"),
        pytest.param("not json", id="malformed"),
    ],
)
def test_malformed_self_selection_is_a_stable_diagnostic(
    tmp_path: Path, content: str
) -> None:
    """The repository selection shares the composition selection schema."""
    selection = tmp_path / ".agents" / "agentic-setup" / "self.json"
    selection.parent.mkdir(parents=True)
    selection.write_text(content, encoding="utf-8")

    with pytest.raises(ValueError, match="repository native selection is invalid"):
        render_native.expected(tmp_path)


def test_unsafe_role_path_names_the_offending_path(tmp_path: Path) -> None:
    """A containment failure must say which role path was refused."""
    with pytest.raises(ValueError, match=r"contained.*: \.\./escape\.agent\.md$"):
        render_native._owned_path(tmp_path, "../escape.agent.md")


def _write_ledger(root: Path, text: str) -> None:
    ledger = root / ".agents" / "agentic-setup" / "native-lock.json"
    ledger.parent.mkdir(parents=True)
    ledger.write_text(text, encoding="utf-8")


def test_ledger_with_a_repeated_hash_is_invalid(tmp_path: Path) -> None:
    """A repeated role key would let the last hash hide an earlier attestation."""
    _write_ledger(
        tmp_path,
        '{"schema_version": 1, "files": '
        '{".github/agents/kit-a.agent.md": "1", ".github/agents/kit-a.agent.md": "2"}}',
    )

    with pytest.raises(ValueError, match=r"ledger is invalid: .*native-lock\.json"):
        render_native._previous_roles(tmp_path)


def test_check_rejects_a_ledger_with_repeated_fields(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A repeated field cannot make a drifted ledger compare equal."""
    monkeypatch.setattr(render_native, "expected", lambda _root: {})
    _write_ledger(tmp_path, '{"schema_version": 1, "files": {"x": "y"}, "files": {}}')

    with pytest.raises(ValueError, match="ledger is invalid"):
        render_native.check(tmp_path)
