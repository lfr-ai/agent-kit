"""Contracts for the bounded native session-context script adapter."""

import io
import json
from pathlib import Path

import pytest
import scripts.session_context as session_context_script


def test_main_emits_the_existing_session_start_context(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
) -> None:
    monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps({"cwd": str(tmp_path)})))

    assert session_context_script.main(["claude"]) == 0
    captured = capsys.readouterr()

    assert json.loads(captured.out) == {
        "hookSpecificOutput": {
            "hookEventName": "SessionStart",
            "additionalContext": (
                f"Active workspace: {tmp_path}\n"
                "Agent entry points: AGENTS.md, PROJECT.md, llms.txt.\n"
                "Missing agent context files: AGENTS.md, PROJECT.md, llms.txt."
            ),
        },
    }
    assert captured.err == ""


def test_copilot_host_also_receives_the_flat_context_field(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
) -> None:
    """Copilot CLI reads top-level context; VS Code reads the same file nested."""
    monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps({"cwd": str(tmp_path)})))

    assert session_context_script.main(["copilot"]) == 0
    output = json.loads(capsys.readouterr().out)

    assert output["additionalContext"].startswith(f"Active workspace: {tmp_path}\n")
    assert output["hookSpecificOutput"] == {
        "hookEventName": "SessionStart",
        "additionalContext": output["additionalContext"],
    }


def test_claude_host_stays_silent_for_a_copilot_payload(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
) -> None:
    """Copilot hosts also run Claude hooks; their own registration adds context."""
    payload = {"cwd": str(tmp_path), "timestamp": "2026-01-01T00:00:00Z"}
    monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps(payload)))

    assert session_context_script.main(["claude"]) == 0
    assert capsys.readouterr() == ("", "")


@pytest.mark.parametrize("synced", [True, False])
def test_main_warns_only_inside_a_onedrive_root(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
    synced: bool,
) -> None:
    """The root comes from OneDrive's variables, not a folder name match."""
    for variable in ("OneDrive", "OneDriveCommercial", "OneDriveConsumer"):
        monkeypatch.delenv(variable, raising=False)
    root = tmp_path / "onedrive-tools"
    workspace = root / "repo"
    workspace.mkdir(parents=True)
    if synced:
        monkeypatch.setenv("OneDriveCommercial", str(root))
    monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps({"cwd": str(workspace)})))

    assert session_context_script.main(["copilot"]) == 0
    context = json.loads(capsys.readouterr().out)["additionalContext"]

    assert context.endswith(session_context_script._SYNCED_WARNING) is synced


def test_main_requires_a_known_host(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr("sys.stdin", io.StringIO("{}"))

    with pytest.raises(SystemExit):
        session_context_script.main(["cursor"])

    assert capsys.readouterr().out == ""


@pytest.mark.parametrize("raw", ["{", "[]", '{"cwd": false}', '{"cwd": []}'])
def test_main_rejects_malformed_and_wrong_type_input(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    raw: str,
) -> None:
    monkeypatch.setattr("sys.stdin", io.StringIO(raw))

    assert session_context_script.main(["claude"]) == 1
    captured = capsys.readouterr()

    assert captured.out == ""
    assert "session context could not be checked:" in captured.err


def test_main_rejects_invalid_utf8_without_a_traceback(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(
        "sys.stdin", io.TextIOWrapper(io.BytesIO(b"\xff"), encoding="utf-8")
    )

    assert session_context_script.main(["claude"]) == 1
    captured = capsys.readouterr()

    assert captured.out == ""
    assert "session context could not be checked:" in captured.err


def test_main_rejects_oversized_input_without_emitting_context(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(
        "sys.stdin", io.StringIO(" " * (session_context_script._MAX_CONTEXT_CHARS + 1))
    )

    assert session_context_script.main(["claude"]) == 1
    captured = capsys.readouterr()

    assert captured.out == ""
    assert captured.err == "session context input is too large\n"
