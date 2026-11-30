"""Verify workload slots are not reused by stale copied contexts."""

import contextvars
import json
import os
from pathlib import Path
import subprocess
import sys

from filelock import FileLock
import pytest
from scripts.workload import (
    TEST_WORKERS_ENV,
    WorkloadTimeoutError,
    hold_workload,
    worker_count,
)

_CHILD_TIMEOUT_SECONDS = 60
_THREAD_VARIABLES = ("GOMAXPROCS", "RAYON_NUM_THREADS")


def test_copied_context_cannot_reuse_workload_after_scope_exits(
    tmp_path: Path,
) -> None:
    lock_path = tmp_path / "workload.lock"
    with hold_workload(lock_path=lock_path, wait_seconds=0):
        copied_context = contextvars.copy_context()

    entered = False

    def attempt_workload() -> None:
        nonlocal entered
        with hold_workload(lock_path=lock_path, wait_seconds=0):
            entered = True

    with FileLock(lock_path, timeout=0):
        with pytest.raises(WorkloadTimeoutError):
            copied_context.run(attempt_workload)
        assert not entered, "a stale context entered while the slot was locked"


@pytest.mark.parametrize(
    ("ci", "cpus", "overrides", "expected"),
    [
        (None, 8, {}, {"GOMAXPROCS": "2", "RAYON_NUM_THREADS": "2"}),
        (None, 1, {}, {"GOMAXPROCS": "1", "RAYON_NUM_THREADS": "1"}),
        ("true", 8, {}, {"GOMAXPROCS": None, "RAYON_NUM_THREADS": None}),
        (
            None,
            8,
            {"RAYON_NUM_THREADS": "7"},
            {"GOMAXPROCS": "2", "RAYON_NUM_THREADS": "7"},
        ),
    ],
)
def test_workload_sets_local_child_thread_defaults_without_overriding_user_settings(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    ci: str | None,
    cpus: int,
    overrides: dict[str, str],
    expected: dict[str, str | None],
) -> None:
    for name in _THREAD_VARIABLES:
        monkeypatch.delenv(name, raising=False)
    if ci is None:
        monkeypatch.delenv("CI", raising=False)
    else:
        monkeypatch.setenv("CI", ci)
    for name, value in overrides.items():
        monkeypatch.setenv(name, value)
    monkeypatch.setattr(os, "cpu_count", lambda: cpus)

    program = (
        "import json, os; "
        "print(json.dumps({name: os.environ.get(name) for name in "
        "('GOMAXPROCS', 'RAYON_NUM_THREADS')}))"
    )
    with hold_workload(lock_path=tmp_path / "workload.lock", wait_seconds=0):
        result = subprocess.run(  # noqa: S603 - fixed interpreter and synthetic code
            [sys.executable, "-c", program],
            capture_output=True,
            text=True,
            timeout=_CHILD_TIMEOUT_SECONDS,
            check=True,
        )
        assert json.loads(result.stdout) == expected

    assert {name: os.environ.get(name) for name in _THREAD_VARIABLES} == {
        name: overrides.get(name) for name in _THREAD_VARIABLES
    }


@pytest.mark.parametrize("override", ["0", "-1", "two", " 3", ""])
def test_worker_override_rejects_values_that_are_not_positive_integers(
    override: str,
) -> None:
    with pytest.raises(ValueError, match=TEST_WORKERS_ENV):
        worker_count(cpus=8, memory_bytes=None, environ={TEST_WORKERS_ENV: override})
