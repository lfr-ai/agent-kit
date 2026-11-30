"""Contracts for the hook that returns a turn without a complete final answer."""

import io
import json
from pathlib import Path

import pytest
from scripts.answer_guard import Host, verdict

from scripts import answer_guard

_ROOT = Path(__file__).resolve().parents[3]
# The completion summary that once reached a user as the whole final message.
_POINTER = "Explanation and migration done; summary below."
_ANSWER = "## Changes\n- Migrated the build backend.\n\ntldr; migrated and verified."


@pytest.mark.parametrize(
    ("message", "expected"),
    [
        (_ANSWER, True),
        ("Answer.\n\nTLDR; done", True),
        ("The table below lists each field.\n\ntldr; explained.", True),
        (
            (
                "The details below summarize the migration:\n\n"
                "- Updated the build backend.\n\n"
                "tldr; backend migrated."
            ),
            True,
        ),
        (_POINTER, False),
        # The summary that passed the marker-only guard and hid a whole report.
        ("The report above is the complete answer.\n\ntldr; done.", False),
        ("Details are in the message above. tldr; done", False),
        ("See above. tldr; done", False),
        ("Full summary below.\ntldr; done", False),
        # Casefolding lengthens "ß"; the marker position must stay in the original text.
        # cspell:ignore Straße
        ("Straße. The details below summarize:\n\ntldr; done", False),
        ("", False),
        (None, False),
        (3, False),
        (["tldr;"], False),
    ],
)
def test_complete_requires_the_closing_summary(message: object, expected: bool) -> None:
    assert answer_guard.complete(message) is expected


@pytest.mark.parametrize(
    "payload",
    [
        {"toolName": "task_complete", "toolArgs": json.dumps({"summary": _POINTER})},
        {"tool_name": "task_complete", "tool_input": {"summary": _POINTER}},
        {"toolName": "task_complete", "toolArgs": json.dumps({"summary": ""})},
    ],
    ids=["copilot", "vscode", "empty-summary"],
)
def test_copilot_denies_a_completion_without_the_full_answer(
    payload: dict[str, object],
) -> None:
    response = verdict(payload, host=Host.COPILOT)

    assert response is not None
    assert response["permissionDecision"] == "deny"
    assert "tldr;" in str(response["permissionDecisionReason"])
    assert response["hookSpecificOutput"] == {
        "hookEventName": "PreToolUse",
        "permissionDecision": "deny",
        "permissionDecisionReason": response["permissionDecisionReason"],
    }


@pytest.mark.parametrize(
    "payload",
    [
        {"toolName": "task_complete", "toolArgs": json.dumps({})},
        {"toolName": "task_complete", "toolArgs": json.dumps({"summary": None})},
        {"toolName": "task_complete", "toolArgs": "{"},
        {"toolName": "task_complete", "toolArgs": None},
        {"toolName": "task_complete", "toolArgs": ["tldr;"]},
        {"toolName": "task_complete"},
    ],
    ids=["no-summary", "null-summary", "bad-json", "null", "not-an-object", "no-args"],
)
def test_copilot_allows_a_completion_it_cannot_read(
    payload: dict[str, object], capsys: pytest.CaptureFixture[str]
) -> None:
    """Copilot caps no repeated denials, so a shape change must not trap the turn."""
    assert verdict(payload, host=Host.COPILOT) is None
    assert "no readable summary" in capsys.readouterr().err


@pytest.mark.parametrize("field", ["toolName", "tool_name"])
def test_hook_matcher_names_the_tool_the_script_judges(field: str) -> None:
    document = json.loads(
        (_ROOT / ".github/hooks/answer-guard.json").read_text(encoding="utf-8")
    )
    matcher = document["hooks"]["preToolUse"][0]["matcher"]
    payload = {field: matcher, "toolArgs": json.dumps({"summary": _POINTER})}

    assert matcher == answer_guard.COMPLETION_TOOL
    assert verdict(payload, host=Host.COPILOT) is not None


@pytest.mark.parametrize(
    "payload",
    [
        {"toolName": "task_complete", "toolArgs": json.dumps({"summary": _ANSWER})},
        {"tool_name": "task_complete", "tool_input": {"summary": _ANSWER}},
        {"toolName": "edit", "toolArgs": json.dumps({"path": "a.py"})},
        {"tool_name": "read_file", "tool_input": {"summary": _POINTER}},
        {"toolName": ["task_complete"]},
        {},
        [],
    ],
)
def test_copilot_allows_full_answers_and_other_tools(payload: object) -> None:
    """VS Code runs pre-tool hooks for every tool, so others must pass untouched."""
    assert verdict(payload, host=Host.COPILOT) is None


def test_claude_blocks_a_stop_without_the_full_answer() -> None:
    payload = {"stop_hook_active": False, "last_assistant_message": _POINTER}

    response = verdict(payload, host=Host.CLAUDE)

    assert response is not None
    assert response["decision"] == "block"
    assert "tldr;" in str(response["reason"])


@pytest.mark.parametrize(
    "payload",
    [
        {"stop_hook_active": False, "last_assistant_message": _ANSWER},
        # The second stop after a block must end the turn, or the hook loops.
        {"stop_hook_active": True, "last_assistant_message": _POINTER},
        # Releases without the field cannot be judged.
        {"stop_hook_active": False},
        # Copilot hosts also run this hook; their own completion hook judges them.
        {
            "timestamp": "2026-01-01T00:00:00Z",
            "stop_hook_active": False,
            "last_assistant_message": _POINTER,
        },
        [],
    ],
    ids=["answered", "already-blocked", "no-message", "copilot-host", "not-an-object"],
)
def test_claude_lets_the_turn_end(payload: object) -> None:
    assert verdict(payload, host=Host.CLAUDE) is None


def _run(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    host: str,
    raw: str,
) -> tuple[int, str, str]:
    monkeypatch.setattr("sys.stdin", io.StringIO(raw))
    code = answer_guard.main([host])
    captured = capsys.readouterr()
    return code, captured.out, captured.err


def test_main_prints_the_native_verdict(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    raw = json.dumps({"last_assistant_message": _POINTER})

    code, out, err = _run(monkeypatch, capsys, "claude", raw)

    assert (code, err) == (0, "")
    assert json.loads(out)["decision"] == "block"


def test_main_prints_the_copilot_denial(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """A deny must leave through stdout with exit 0; a failed hook denies blindly."""
    raw = json.dumps({"toolName": "task_complete", "toolArgs": {"summary": _POINTER}})

    code, out, err = _run(monkeypatch, capsys, "copilot", raw)

    assert (code, err) == (0, "")
    assert json.loads(out)["hookSpecificOutput"]["permissionDecision"] == "deny"


def test_main_prints_nothing_for_a_full_answer(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    raw = json.dumps({"toolName": "task_complete", "toolArgs": {"summary": _ANSWER}})

    assert _run(monkeypatch, capsys, "copilot", raw) == (0, "", "")


@pytest.mark.parametrize(
    "raw", ["{", "x" * (answer_guard._MAX_INPUT_CHARS + 1)], ids=["json", "size"]
)
def test_unreadable_input_is_reported_and_allows_the_turn(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], raw: str
) -> None:
    """A failed pre-tool hook denies the call, so the guard must not fail closed."""
    code, out, err = _run(monkeypatch, capsys, "copilot", raw)

    assert (code, out) == (0, "")
    assert "answer guard" in err
