"""Static gate failures are visible without changing registry-order results."""

from collections.abc import Buffer
from contextlib import nullcontext
import io
import re
import sys
import threading

import pytest
import scripts.verify as verify_module

_MISSING = "lint-imports"
_MESSAGE = f"architecture: required executable {_MISSING} is missing"
_DEADLOCK_GUARD_SECONDS = 10


def _which(name: str) -> str | None:
    return None if name == _MISSING else name


def _unexpected_gate(
    name: str, resolved: list[str], env: dict[str, str], *, capture: bool
) -> tuple[int, str]:
    del resolved, env, capture
    pytest.fail(f"{name} must not start without its executable")


@pytest.fixture
def missing_architecture_tool(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Hide the architecture gate executable and record every started gate."""
    started: list[str] = []

    def run_gate(
        name: str, resolved: list[str], env: dict[str, str], *, capture: bool
    ) -> tuple[int, str]:
        del resolved, env, capture
        started.append(name)
        return 0, ""

    monkeypatch.setattr(verify_module.shutil, "which", _which)
    monkeypatch.setattr(verify_module, "_run_gate", run_gate)
    return started


def test_static_summary_names_the_missing_executable(
    missing_architecture_tool: list[str], capsys: pytest.CaptureFixture[str]
) -> None:
    """The summary row of a gate that never started states the missing executable."""
    assert verify_module._run_static({}) == 1

    out = capsys.readouterr().out
    gates, summary = out.split("Summary:", 1)
    row = (
        rf"^  architecture  FAIL \(1\) {{4}}[ \d]{{4}}\d\.\d s  {re.escape(_MESSAGE)}$"
    )
    assert re.search(row, summary, re.MULTILINE)
    assert f"Gate: architecture\n{_MESSAGE}\n" in gates
    assert "architecture" not in missing_architecture_tool
    assert re.search(r"^  docs {10}pass {8}[ \d]{4}\d\.\d s$", summary, re.MULTILINE)


def test_missing_executable_fails_static_run_even_when_others_pass(
    missing_architecture_tool: list[str],
) -> None:
    """Every other static gate still runs; the missing tool alone fails the run."""
    static = set(verify_module._CHECKS) - {"lock", "tests", "architecture"}

    assert verify_module._run_static({}) == 1
    assert set(missing_architecture_tool) == static


def test_static_reports_failure_before_slow_gate_finishes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Report the completed failure live, but choose the final code in registry order."""
    static = [name for name in verify_module._CHECKS if name not in {"lock", "tests"}]
    slow, fast = static[:2]
    diagnostic = "settings.toml: unexpected closing bracket"
    slow_started = threading.Event()
    published = threading.Event()
    reported_while_running = False
    ran: list[str] = []

    class Console(io.BytesIO):
        def write(self, data: Buffer, /) -> int:
            count = super().write(data)
            text = self.getvalue().decode()
            failed = "fail" in text.casefold() or re.search(r"\b23\b", text)
            if failed and all(part in text for part in (fast, diagnostic)):
                published.set()
            return count

    def run_gate(
        name: str, resolved: list[str], env: dict[str, str], *, capture: bool
    ) -> tuple[int, str]:
        nonlocal reported_while_running
        ran.append(name)
        if name == slow:
            slow_started.set()
            # Only a published diagnostic releases this gate on the passing path.
            reported_while_running = published.wait(timeout=_DEADLOCK_GUARD_SECONDS)
            return 7, "earlier registry entry also failed\n"
        if name == fast:
            assert slow_started.wait(timeout=_DEADLOCK_GUARD_SECONDS), (
                f"{slow} never started"
            )
            return 23, f"{diagnostic}\n"
        return 0, ""

    console = Console()
    monkeypatch.setattr(sys, "stdout", io.TextIOWrapper(console, encoding="utf-8"))
    monkeypatch.setattr(
        sys, "stderr", io.TextIOWrapper(console, encoding="utf-8", line_buffering=True)
    )
    monkeypatch.setattr(sys, "argv", ["verify.py", "static"])
    monkeypatch.setattr(verify_module, "hold_workload", nullcontext)
    monkeypatch.setattr(verify_module, "_WORKERS", 2)
    monkeypatch.setattr(verify_module.shutil, "which", lambda name: name)
    monkeypatch.setattr(verify_module, "_run_gate", run_gate)

    assert verify_module.main() == 7, (
        "registry order, not completion order, selects the exit code"
    )
    assert sorted(ran) == sorted(static), "every static gate must run exactly once"
    summary = console.getvalue().decode().split("Summary:", 1)[1]
    rows = re.findall(r"^  (\S+)\s+(pass|FAIL \(\d+\))", summary, re.MULTILINE)
    statuses = {slow: "FAIL (7)", fast: "FAIL (23)"}
    assert rows == [(name, statuses.get(name, "pass")) for name in static]
    assert reported_while_running, (
        f"{fast} failure and diagnostic {diagnostic!r} were not visible while {slow} was running"
    )


def test_captured_gate_records_missing_executable_as_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A captured gate result carries the reason it never ran."""
    monkeypatch.setattr(verify_module.shutil, "which", _which)
    monkeypatch.setattr(verify_module, "_run_gate", _unexpected_gate)

    result = verify_module._captured(
        "architecture", verify_module._CHECKS["architecture"], {}
    )

    assert result.code == 1
    assert result.error == _MESSAGE
    assert result.output == f"{_MESSAGE}\n"


def test_streamed_gate_reports_missing_executable_on_stderr(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """A single named gate fails with the missing executable on stderr."""
    monkeypatch.setattr(verify_module.shutil, "which", _which)
    monkeypatch.setattr(verify_module, "_run_gate", _unexpected_gate)

    code = verify_module._stream(
        "architecture", verify_module._CHECKS["architecture"], {}
    )

    assert code == 1
    captured = capsys.readouterr()
    assert captured.err == f"{_MESSAGE}\n"
    assert "Gate: architecture" not in captured.out
