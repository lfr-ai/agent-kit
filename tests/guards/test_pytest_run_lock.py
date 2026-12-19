"""Test controllers share the workload slot, regardless of worker count."""

from pathlib import Path

from filelock import FileLock, Timeout
import pytest
import scripts.verify as verify_module
import tests.conftest as conftest_module

from scripts import workload


def _config(dist: str, workers: int, query: str = "") -> pytest.Config:
    """Return an unparsed real configuration with only the options the hooks read."""
    config = pytest.Config(pytest.PytestPluginManager())
    config.option.dist = dist
    config.option.tx = ["popen"] * workers
    for name in conftest_module._QUERY_OPTIONS:
        setattr(config.option, name, name == query)
    return config


@pytest.fixture
def run_lock(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    """Point the run-lock hooks at a private lock that fails instead of waiting."""
    path = tmp_path / "run.lock"
    monkeypatch.setattr(
        conftest_module,
        "hold_workload",
        lambda: workload.hold_workload(lock_path=path, wait_seconds=0),
    )
    return path


@pytest.mark.parametrize("dist", ["load", "worksteal"])
def test_parallel_runs_queue_behind_a_held_run_lock(run_lock: Path, dist: str) -> None:
    config = _config(dist, workers=2)
    with FileLock(run_lock), pytest.raises(pytest.UsageError, match="still holds"):
        conftest_module.pytest_configure(config)

    assert conftest_module._RUN_LOCK not in config.stash


@pytest.mark.parametrize("query", [*conftest_module._QUERY_OPTIONS])
def test_query_only_runs_never_wait_for_the_run_lock(
    run_lock: Path, query: str
) -> None:
    config = _config("load", 2, query)
    with FileLock(run_lock):
        conftest_module.pytest_configure(config)

    assert conftest_module._RUN_LOCK not in config.stash


@pytest.mark.parametrize(
    ("dist", "workers"),
    [
        ("no", 0),
        # --dist without -n starts no workers, so xdist runs the tests serially.
        ("worksteal", 0),
    ],
)
def test_serial_runs_queue_behind_a_held_parallel_run_lock(
    run_lock: Path, dist: str, workers: int
) -> None:
    config = _config(dist, workers)
    try:
        with FileLock(run_lock), pytest.raises(pytest.UsageError, match="still holds"):
            conftest_module.pytest_configure(config)
    finally:
        conftest_module.pytest_unconfigure(config)


def test_xdist_workers_never_take_the_run_lock_their_controller_holds(
    monkeypatch: pytest.MonkeyPatch, run_lock: Path
) -> None:
    config = _config("load", workers=2)
    monkeypatch.setattr(config, "workerinput", {}, raising=False)
    with FileLock(run_lock):
        conftest_module.pytest_configure(config)

    assert conftest_module._RUN_LOCK not in config.stash


def test_parallel_run_holds_the_run_lock_until_unconfigure(run_lock: Path) -> None:
    config = _config("load", workers=2)
    conftest_module.pytest_configure(config)
    try:
        with pytest.raises(Timeout):
            FileLock(run_lock).acquire(timeout=0)
    finally:
        conftest_module.pytest_unconfigure(config)

    with FileLock(run_lock, timeout=0):
        pass


def test_test_gate_kill_allows_the_run_lock_wait_before_the_session_clock() -> None:
    """A queued run starts pytest's session timeout late; a hard kill prints nothing."""
    wait = workload.WAIT_SECONDS
    budget = (
        verify_module._TESTS_SESSION_TIMEOUT_SECONDS
        + verify_module._TESTS_SUMMARY_MARGIN_SECONDS
        + wait
    )

    assert wait == verify_module._TESTS_RUN_LOCK_WAIT_SECONDS
    assert budget <= verify_module._TESTS_TIMEOUT_SECONDS


def test_second_run_waits_reports_and_fails_clearly_while_the_lock_is_held(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = tmp_path / "run.lock"
    held = FileLock(path)
    held.acquire()
    try:
        with (
            pytest.raises(workload.WorkloadTimeoutError, match="still holds"),
            workload.hold_workload(lock_path=path, wait_seconds=0),
        ):
            pass
    finally:
        held.release()

    assert "Waiting up to 0 s for another Agent Kit workload" in capsys.readouterr().err


def test_run_lock_is_acquired_without_waiting_once_released(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = tmp_path / "run.lock"
    with FileLock(path):
        pass

    with workload.hold_workload(lock_path=path, wait_seconds=0):
        pass
    assert capsys.readouterr().err == ""
