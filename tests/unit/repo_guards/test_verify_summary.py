"""A gate whose executable is missing fails visibly in the verification summary."""

import re

import pytest
import scripts.verify as verify_module

_MISSING = "lint-imports"
_MESSAGE = f"architecture: required executable {_MISSING} is missing"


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
