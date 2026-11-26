"""Tests for the agent configuration facade's gate registry validation."""

import importlib.util
from pathlib import Path
from types import ModuleType

import pytest

_ROOT = Path(__file__).resolve().parents[3]
_FACADE = _ROOT / ".agents/guard/verify_agent_config.py"


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("verify_agent_config", _FACADE)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


facade = _load()


def _never_run(*_args: object, **_kwargs: object) -> None:
    pytest.fail("No gate may run when the facade's registry check fails.")


def _write_verifier(root: Path, source: str) -> Path:
    verifier = root / "scripts/verify.py"
    verifier.parent.mkdir(parents=True)
    verifier.write_text(source, encoding="utf-8")
    return verifier


def test_every_facade_gate_is_registered_in_the_canonical_verifier() -> None:
    """The facade's fixed gate list cannot drift from ``scripts/verify.py``."""
    registered = facade.registered_gates(_ROOT / "scripts/verify.py")

    assert set(facade.GATES) <= registered


def test_registry_reads_annotated_and_network_checks(tmp_path: Path) -> None:
    verifier = _write_verifier(
        tmp_path,
        "_CHECKS: dict[str, tuple[str, ...]] = {'source': ('a',)}\n"
        "_NETWORK_CHECKS = {'dependencies': ('b',)}\n"
        "_OTHER = {'native': ('c',)}\n",
    )

    assert facade.registered_gates(verifier) == {"source", "dependencies"}


def test_unregistered_gate_fails_before_running_anything(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    registered = ", ".join(f"{gate!r}: ()" for gate in facade.GATES[1:])
    _write_verifier(tmp_path, f"_CHECKS = {{{registered}}}\n")
    monkeypatch.setattr(facade.subprocess, "run", _never_run)

    assert facade.main(["--root", str(tmp_path)]) == 1
    assert "'source'" in capsys.readouterr().err


@pytest.mark.parametrize("source", ["_CHECKS = {\n", "\x00"])
def test_unreadable_registry_is_reported_without_a_traceback(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    source: str,
) -> None:
    _write_verifier(tmp_path, source)
    monkeypatch.setattr(facade.subprocess, "run", _never_run)

    assert facade.main(["--root", str(tmp_path)]) == 1
    assert "Cannot read the gate registry" in capsys.readouterr().err


def test_missing_verifier_is_reported(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert facade.main(["--root", str(tmp_path)]) == 1
    assert "scripts/verify.py" in capsys.readouterr().err
