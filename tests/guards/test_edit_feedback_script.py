"""Contracts for the advisory post-edit feedback hook."""

import io
import json
from pathlib import Path, PurePosixPath
import re
import subprocess
from types import SimpleNamespace
from typing import NoReturn
from unittest.mock import Mock

import pytest
from scripts.checks.conventions import file_options

from scripts import edit_feedback

_ROOT = Path(__file__).resolve().parents[2]
_CLEAN = '"""Clean module."""\n'
_SECTIONED = (
    '"""Module."""\n\n\n'
    "def parse(value: object) -> str:\n"
    '    """Parse a value.\n\n'
    "    Args:\n"
    "        value: Untrusted input.\n\n"
    "    Returns:\n"
    "        The text.\n"
    '    """\n'
    "    return str(value)\n"
)


@pytest.mark.parametrize(
    ("payload", "expected"),
    [
        ({"tool_input": {"file_path": "/repo/a.py"}}, "/repo/a.py"),
        ({"toolArgs": {"path": "a.py"}, "cwd": "/repo"}, "/repo/a.py"),
        ({"toolArgs": json.dumps({"filePath": "/repo/b.py"})}, "/repo/b.py"),
    ],
)
def test_edited_file_reads_each_host_payload_shape(
    payload: dict[str, object], expected: str
) -> None:
    (path,) = edit_feedback.edited_files(payload)

    assert path.as_posix().endswith(expected)


_PATCH = (
    "*** Begin Patch\n"
    "*** Add File: /repo/new.py\n+x = 1\n"
    "*** Update File: /repo/old.py\n*** Move to: /repo/moved.py\n@@\n-a\n+b\n"
    "*** Delete File: /repo/gone.py\n"
    "*** End Patch\n"
)


@pytest.mark.parametrize(
    "payload",
    [
        {"tool_name": "apply_patch", "tool_input": {"input": _PATCH}},
        {"toolName": "apply_patch", "toolArgs": json.dumps({"input": _PATCH})},
        {"toolName": "apply_patch", "toolArgs": _PATCH},
    ],
    ids=["vscode", "json-text", "freeform"],
)
def test_apply_patch_names_every_written_file(payload: dict[str, object]) -> None:
    """Added, updated and renamed files get feedback; deleted files do not."""
    paths = edit_feedback.edited_files(payload)

    assert [path.name for path in paths] == ["new.py", "old.py", "moved.py"]


def test_multi_replace_names_each_file_once() -> None:
    replacement = {"oldString": "a", "newString": "b"}
    payload = {
        "tool_name": "multi_replace_string_in_file",
        "tool_input": {
            "replacements": [
                {"filePath": "/repo/a.py", **replacement},
                {"filePath": "/repo/b.py", **replacement},
                {"filePath": "/repo/a.py", **replacement},
                {"filePath": 3, **replacement},
                "not a replacement",
            ]
        },
    }

    paths = edit_feedback.edited_files(payload)

    assert [path.name for path in paths] == ["a.py", "b.py"]


@pytest.mark.parametrize(
    "payload",
    [
        [],
        {},
        {"toolArgs": "{"},
        {"toolArgs": ["a.py"]},
        {"tool_input": {"command": "ls"}},
        {"tool_input": {"file_path": ""}},
        {"tool_input": {"file_path": 3}},
        {"toolName": "view", "toolArgs": {"path": "a.py"}},
        {"tool_name": "read_file", "tool_input": {"filePath": "a.py"}},
        {"toolName": [], "toolArgs": {"path": "a.py"}},
        {"tool_name": {}, "tool_input": {"file_path": "a.py"}},
        {"tool_name": "apply_patch", "tool_input": {"input": "*** Begin Patch\n"}},
        {"toolArgs": "[" * 100_000 + "]" * 100_000},
    ],
)
def test_edited_file_ignores_payloads_without_a_file(payload: object) -> None:
    assert edit_feedback.edited_files(payload) == ()


@pytest.mark.parametrize(
    ("relative", "event"),
    [
        (".github/hooks/edit-feedback.json", "postToolUse"),
        (".claude/settings.json", "PostToolUse"),
    ],
)
def test_hook_matchers_name_only_tools_that_yield_feedback(
    relative: str, event: str
) -> None:
    """Each matcher alternative must be an edit tool the script reads a path from."""
    document = json.loads((_ROOT / relative).read_text(encoding="utf-8"))
    tools = set(document["hooks"][event][0]["matcher"].split("|"))

    assert tools <= edit_feedback.EDIT_TOOLS
    for tool in tools:
        payload = {"toolName": tool, "toolArgs": {"path": "a.py"}, "cwd": "/repo"}
        assert edit_feedback.edited_files(payload) != ()


@pytest.mark.parametrize(
    ("tool", "arguments"),
    [
        ("apply_patch", {"input": "*** Begin Patch\n*** Update File: a.py\n"}),
        ("multi_replace_string_in_file", {"replacements": [{"filePath": "a.py"}]}),
    ],
)
def test_copilot_matcher_selects_multi_file_edit_tools(
    tool: str, arguments: dict[str, object]
) -> None:
    """Copilot anchors the matcher regex, so each edit tool must be an alternative."""
    document = json.loads(
        (_ROOT / ".github/hooks/edit-feedback.json").read_text(encoding="utf-8")
    )
    matcher = document["hooks"]["postToolUse"][0]["matcher"]
    payload = {"toolName": tool, "toolArgs": arguments, "cwd": "/repo"}

    assert re.fullmatch(f"(?:{matcher})", tool) is not None
    assert edit_feedback.edited_files(payload) != ()


@pytest.mark.parametrize(
    ("relative", "expected"),
    [
        ("tests/unit/test_x.py", ()),
        ("src/agent_kit/core/x.py", ("--magic-numbers", "--docstrings")),
        ("scripts/x.py", ("--magic-numbers", "--docstrings")),
        ("packages/a/.apm/skills/s/assets/x.py", ("--magic-numbers", "--docstrings")),
        (
            "packages/a/.apm/skills/s/assets/x.py.template",
            ("--templates", "--magic-numbers", "--docstrings"),
        ),
        ("noxfile.py", None),
    ],
)
def test_file_options_match_the_conventions_gate_scope(
    relative: str, expected: tuple[str, ...] | None
) -> None:
    assert file_options(PurePosixPath(relative)) == expected


def test_patch_batches_each_gate_by_scope_and_resolved_path(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path.resolve()
    sources = [root / "scripts" / f"probe_{index}.py" for index in range(5)]
    tests = [root / "tests" / f"test_{index}.py" for index in range(2)]
    template = root / "packages" / "probe.py.template"
    for path in [*sources, *tests, template]:
        path.parent.mkdir(exist_ok=True)
        path.write_text(_CLEAN, encoding="utf-8")
    calls: list[list[str]] = []

    def record(command: list[str], *, root: Path, deadline: float) -> None:
        calls.append(command)

    lookup = Mock(wraps=edit_feedback.find_ruff_bin)
    monkeypatch.setattr(edit_feedback, "find_ruff_bin", lookup)
    monkeypatch.setattr(edit_feedback, "_run", record)
    edit_feedback.report((*sources, *tests, template, sources[0]), root=root)
    assert lookup.call_count == 1
    assert len(calls) == 5
    batches = [
        [argument for argument in call if argument.startswith(str(root))]
        for call in calls
    ]
    python = list(map(str, [*sources, *tests]))
    assert batches.count(python) == 2
    assert list(map(str, sources)) in batches
    assert list(map(str, tests)) in batches
    assert [str(template)] in batches

    edit_feedback.report((sources[0],), root=root)
    assert lookup.call_count == 2


def test_findings_skip_files_outside_the_root_or_not_python(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "repo"
    (root / "scripts").mkdir(parents=True)
    outside = tmp_path / "outside.py"
    outside.write_text(_SECTIONED, encoding="utf-8")
    notes = root / "scripts" / "notes.md"
    notes.write_text("# Notes\n", encoding="utf-8")
    lookup = Mock(wraps=edit_feedback.find_ruff_bin)
    monkeypatch.setattr(edit_feedback, "find_ruff_bin", lookup)

    assert edit_feedback.findings(outside, root=root) == ""
    assert edit_feedback.findings(notes, root=root) == ""
    assert edit_feedback.findings(root / "scripts" / "absent.py", root=root) == ""

    template = root / "packages" / "probe.py.template"
    template.parent.mkdir()
    template.write_text(_CLEAN, encoding="utf-8")
    run = Mock(return_value=None)
    monkeypatch.setattr(edit_feedback, "_run", run)
    edit_feedback.report((outside, notes, template), root=root)
    lookup.assert_not_called()
    run.assert_called_once()
    assert "--templates" in run.call_args.args[0]


@pytest.mark.slow
def test_findings_report_convention_violations_and_pass_clean_files(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Test real-tool diagnostics independently of the production hook deadline.
    monkeypatch.setattr(edit_feedback, "_DEADLINE_SECONDS", 120)
    probe = tmp_path / "scripts" / "probe.py"
    probe.parent.mkdir()
    probe.write_text(_SECTIONED, encoding="utf-8")
    report = edit_feedback.findings(probe, root=tmp_path)
    probe.write_text(_CLEAN, encoding="utf-8")

    assert "one-line summary" in report
    assert edit_feedback.findings(probe, root=tmp_path) == ""


def test_findings_report_formatting_only_failures(tmp_path: Path) -> None:
    """A file whose only defect is formatting must still yield a finding."""
    probe = tmp_path / "tests" / "probe.py"
    probe.parent.mkdir()
    probe.write_text('"""Probe."""\n\nvalue=( 1 )\n', encoding="utf-8")

    assert "probe.py" in edit_feedback.findings(probe, root=tmp_path)


def test_stalled_gate_reports_a_note_before_the_host_kills_the_hook(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """All gates share one deadline under the 30 s host limit; a stall ends the run."""
    probe = tmp_path / "probe.py"
    probe.write_text(_CLEAN, encoding="utf-8")
    calls: list[tuple[list[str], object]] = []

    def stall(command: list[str], **kwargs: object) -> NoReturn:
        calls.append((command, kwargs.get("timeout")))
        raise subprocess.TimeoutExpired(command, edit_feedback._DEADLINE_SECONDS)

    monkeypatch.setattr(edit_feedback.subprocess, "run", stall)

    assert "task check" in edit_feedback.findings(probe, root=tmp_path)
    ((command, timeout),) = calls
    assert isinstance(timeout, float)
    assert 0 < timeout <= edit_feedback._DEADLINE_SECONDS < 30
    # A `python -m ruff` grandchild would outlive the timeout on Windows.
    assert Path(command[0]).stem.lower() == "ruff"


def test_failed_gate_without_output_still_reports_a_diagnostic(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    probe = tmp_path / "probe.py"
    probe.write_text(_CLEAN, encoding="utf-8")

    def fail_silently(
        command: list[str], **_: object
    ) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(command, 1, "", "")

    monkeypatch.setattr(edit_feedback, "find_ruff_bin", lambda: Path("ruff.exe"))
    monkeypatch.setattr(edit_feedback.subprocess, "run", fail_silently)

    report = edit_feedback.findings(probe, root=tmp_path)

    assert report.strip(), "a nonzero gate with empty output must still be reported"


def test_timeout_preserves_partial_batch_output_and_stops(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def stall(command: list[str], **_: object) -> NoReturn:
        assert command == ["first"]
        raise subprocess.TimeoutExpired(
            command, 1, output=b"a.py: first\n", stderr=b"b.py: second\xef"
        )

    monkeypatch.setattr(edit_feedback.subprocess, "run", stall)
    report = edit_feedback._reports([["first"], ["second"]], root=tmp_path)
    assert "task check" in report
    assert "a.py: first" in report
    assert "b.py: second" in report


def test_gates_after_an_exhausted_deadline_are_not_started(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    started: list[list[str]] = []
    now = 0.0

    def run(command: list[str], **_: object) -> subprocess.CompletedProcess[str]:
        nonlocal now
        started.append(command)
        now += edit_feedback._DEADLINE_SECONDS + 1
        return subprocess.CompletedProcess(command, 1, "slow finding", "")

    monkeypatch.setattr(edit_feedback.subprocess, "run", run)
    monkeypatch.setattr(edit_feedback, "time", SimpleNamespace(monotonic=lambda: now))

    report = edit_feedback._reports([["first"], ["second"]], root=tmp_path)

    assert started == [["first"]]
    assert report == f"slow finding\n{edit_feedback._TIMED_OUT}"


def test_copilot_response_carries_flat_and_nested_context() -> None:
    response = edit_feedback.response("finding", host=edit_feedback.Host.COPILOT)

    nested = response["hookSpecificOutput"]
    assert isinstance(nested, dict)
    assert response["additionalContext"] == nested["additionalContext"]


def test_claude_response_uses_hook_specific_output() -> None:
    response = edit_feedback.response("finding", host=edit_feedback.Host.CLAUDE)

    assert response == {
        "hookSpecificOutput": {
            "hookEventName": "PostToolUse",
            "additionalContext": (
                "Fix these findings in the file you just edited:\nfinding"
            ),
        }
    }


def test_copilot_response_truncates_long_reports() -> None:
    response = edit_feedback.response("x" * 10_000, host=edit_feedback.Host.COPILOT)

    context = response["additionalContext"]
    assert isinstance(context, str)
    assert context.endswith("[findings truncated]")
    assert len(context) < 5_000


@pytest.mark.parametrize("text", ["雪🙂", "\x00", '\\"'])
def test_copilot_report_stays_bounded_after_json_serialization(text: str) -> None:
    report = text * 10_000
    output = edit_feedback.response(report, host=edit_feedback.Host.COPILOT)
    context = output["additionalContext"]
    assert isinstance(context, str)
    assert context.endswith("[findings truncated]")
    assert len(json.dumps(output).encode("utf-8")) < 10_000


def test_main_is_silent_for_clean_or_unrelated_edits(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    payload = {"tool_input": {"file_path": str(_ROOT / "README.md")}}
    monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps(payload)))

    assert edit_feedback.main(["claude"]) == 0
    assert capsys.readouterr().out == ""


def test_main_emits_findings_for_the_named_host(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(edit_feedback, "report", lambda paths: f"{paths[0].name}:1: x")
    payload = {"toolArgs": {"path": "a.py"}, "cwd": str(_ROOT)}
    monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps(payload)))

    assert edit_feedback.main(["copilot"]) == 0
    output = json.loads(capsys.readouterr().out)
    assert output["additionalContext"].endswith("a.py:1: x")


@pytest.mark.parametrize(
    "payload",
    [
        {"timestamp": 1, "toolName": "edit", "toolArgs": {"path": "a.py"}},
        {"timestamp": "2026-11-24T00:00:00Z", "tool_name": "Edit", "tool_input": {}},
    ],
    ids=["camel-case", "vscode-compatible"],
)
def test_claude_hook_run_by_a_copilot_host_exits_quietly(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    payload: dict[str, object],
) -> None:
    """Copilot also runs ``.claude/settings.json`` hooks; only Claude Code's count."""

    def unexpected(paths: tuple[Path, ...]) -> NoReturn:
        raise AssertionError(paths)

    monkeypatch.setattr(edit_feedback, "report", unexpected)
    monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps(payload)))

    assert edit_feedback.main(["claude"]) == 0
    assert capsys.readouterr() == ("", "")


def test_claude_payload_still_targets_the_claude_hook() -> None:
    payload = {"session_id": "s", "tool_name": "Edit", "tool_input": {}}

    assert edit_feedback.targets(payload, host=edit_feedback.Host.CLAUDE)


@pytest.mark.parametrize(
    "raw",
    ["{", "x" * (edit_feedback._MAX_INPUT_CHARS + 1)],
    ids=["malformed", "oversized"],
)
def test_main_rejects_unusable_input_without_output(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], raw: str
) -> None:
    monkeypatch.setattr("sys.stdin", io.StringIO(raw))

    assert edit_feedback.main(["claude"]) == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "edit feedback" in captured.err
