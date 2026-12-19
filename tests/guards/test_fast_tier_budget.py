"""Test-controller progress and fast-tier deadlines stay visible."""

from collections.abc import Mapping
import io
from pathlib import Path
from typing import Literal

import pytest
import tests.conftest as conftest_module
from tests.conftest import FastTierBudget

from scripts import workload

_BUDGET = conftest_module._FAST_TIER_BUDGET_SECONDS
_NODE = "tests/unit/test_example.py::test_example"


def test_controller_names_a_failed_phase_immediately(
    pytestconfig: pytest.Config,
) -> None:
    """Only failures add a line to the ordinary dot progress."""
    console = io.StringIO()
    reporter = pytest.TerminalReporter(pytestconfig, file=console)
    live = conftest_module.LiveFailures(terminal=reporter)
    success = pytest.TestReport(
        _NODE, ("example.py", 0, "x"), {}, "passed", None, "call"
    )
    live.pytest_runtest_logreport(success)
    assert console.getvalue() == ""

    failed = pytest.TestReport(
        _NODE, ("example.py", 0, "x"), {}, "failed", "error", "teardown"
    )
    live.pytest_runtest_logreport(failed)
    assert f"FAILED (teardown): {_NODE}" in console.getvalue()


def _budget(
    keywords: Mapping[str, Literal[1]],
    phases: tuple[float, ...],
    *,
    enforce: bool = True,
) -> FastTierBudget:
    """Return a budget that has seen one test's setup, call and teardown reports."""
    budget = FastTierBudget(enforce=enforce)
    for when, seconds in zip(("setup", "call", "teardown"), phases, strict=False):
        budget.pytest_runtest_logreport(
            pytest.TestReport(
                _NODE,
                ("x.py", 0, "x"),
                keywords,
                "passed",
                None,
                when,
                duration=seconds,
            )
        )
    return budget


@pytest.mark.parametrize("tier", ["unit", "property", "guards"])
def test_enforcing_run_fails_on_a_fast_test_whose_phases_exceed_the_budget(
    tier: str,
) -> None:
    budget = _budget({tier: 1}, (1.0, _BUDGET - 1.0, 0.5))

    assert budget.exit_status(pytest.ExitCode.OK) == pytest.ExitCode.TESTS_FAILED
    title, line, advice = budget.report()
    assert "fails this run" in title
    assert line.endswith(_NODE)
    assert "slow" in advice


@pytest.mark.parametrize(
    "keywords",
    [{"unit": 1, "slow": 1}, {"integration": 1}, {}],
    ids=["slow", "integration", "unmarked"],
)
def test_slow_and_integration_tests_are_outside_the_budget(
    keywords: Mapping[str, Literal[1]],
) -> None:
    budget = _budget(keywords, (_BUDGET * 2,))

    assert budget.exit_status(pytest.ExitCode.OK) == pytest.ExitCode.OK
    assert budget.report() == []


def test_a_fast_test_exactly_at_the_budget_passes() -> None:
    budget = _budget({"unit": 1}, (_BUDGET,))

    assert budget.exit_status(pytest.ExitCode.OK) == pytest.ExitCode.OK
    assert budget.report() == []


def test_local_run_reports_without_failing() -> None:
    budget = _budget({"unit": 1}, (_BUDGET + 1,), enforce=False)

    assert budget.exit_status(pytest.ExitCode.OK) == pytest.ExitCode.OK
    assert "fails on CI" in budget.report()[0]


def test_a_failed_run_keeps_its_own_exit_status() -> None:
    budget = _budget({"unit": 1}, (_BUDGET + 1,))

    status = budget.exit_status(pytest.ExitCode.INTERRUPTED)

    assert status == pytest.ExitCode.INTERRUPTED


def test_the_documented_budget_matches_the_enforced_one() -> None:
    readme = Path(conftest_module.__file__).with_name("README.md")

    assert f"within {_BUDGET:.0f} seconds" in readme.read_text(encoding="utf-8")


@pytest.mark.parametrize(("ci", "enforced"), [("true", True), ("", False)])
def test_only_ci_enforces_the_budget_and_workers_never_track_it(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, ci: str, *, enforced: bool
) -> None:
    monkeypatch.setenv("CI", ci)
    # The controller takes the run lock; a private one keeps it off the real slot.
    monkeypatch.setattr(
        conftest_module,
        "hold_workload",
        lambda: workload.hold_workload(lock_path=tmp_path / "run.lock", wait_seconds=0),
    )
    controller = pytest.Config(pytest.PytestPluginManager())
    controller.option.dist = "no"
    worker = pytest.Config(pytest.PytestPluginManager())
    monkeypatch.setattr(worker, "workerinput", {}, raising=False)
    for config in (controller, worker):
        for name in conftest_module._QUERY_OPTIONS:
            setattr(config.option, name, False)
        conftest_module.pytest_configure(config)
    # A leaked slot is finalized later inside another test's context and fails there.
    conftest_module.pytest_unconfigure(controller)

    budget = controller.pluginmanager.get_plugin("fast-tier-budget")
    assert isinstance(budget, FastTierBudget)
    budget.pytest_runtest_logreport(
        pytest.TestReport(
            _NODE,
            ("x.py", 0, "x"),
            {"unit": 1},
            "passed",
            None,
            "call",
            duration=_BUDGET + 1,
        )
    )
    failed = budget.exit_status(pytest.ExitCode.OK) == pytest.ExitCode.TESTS_FAILED
    assert failed is enforced
    assert worker.pluginmanager.get_plugin("fast-tier-budget") is None
