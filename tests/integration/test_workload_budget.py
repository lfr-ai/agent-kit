"""Regressions for the APM smoke workload budget."""

from concurrent.futures import Future, ThreadPoolExecutor
from contextlib import ExitStack
import os
from pathlib import Path
import subprocess
import sys
from unittest.mock import patch

from filelock import FileLock
import pytest

from scripts import apm_smoke, workload

_ROOT = Path(__file__).resolve().parents[2]
_SIGNAL_TIMEOUT_SECONDS = 60
_OBSERVATION_SECONDS = 3
_EXIT_TIMEOUT_SECONDS = 30
_CLEANUP_TIMEOUT_SECONDS = 10
_RELEASE_TIMEOUT_SECONDS = 120
_NESTED_CHILD_TIMEOUT_SECONDS = 90

_CHILD_PROGRAM = """
from pathlib import Path
import sys

from filelock import FileLock

from scripts import apm_smoke

directory = Path(sys.argv[1])
role = sys.argv[2]
release_timeout = float(sys.argv[3])
first_finished = directory / "first-finished"


def smoke_sources(**_kwargs: object) -> int:
    if role == "second" and not first_finished.is_file():
        (directory / "overlap").touch()
    # Signal before the test gate, so the gate cannot hide overlapping smokes.
    print("FAKE_SMOKE_ENTERED", flush=True)
    with FileLock(directory / "fake-release.lock", timeout=release_timeout):
        pass
    if role == "first":
        first_finished.touch()
    return 0


apm_smoke._smoke_apm_executable = lambda: "synthetic-apm"
apm_smoke._source_is_valid = lambda: True
apm_smoke._smoke_sources = smoke_sources
sys.argv = ["apm_smoke", "--session"]
print("FAKE_SMOKE_READY", flush=True)
raise SystemExit(apm_smoke.main())
"""

_NESTED_CHILD_PROGRAM = """
from pathlib import Path
import sys

from scripts import apm_smoke, workload

lock_path = Path(sys.argv[1])
completed = Path(sys.argv[2])


def smoke_sources(**_kwargs: object) -> int:
    completed.touch()
    return 0


apm_smoke.hold_workload = lambda: workload.hold_workload(
    lock_path=lock_path, wait_seconds=0
)
apm_smoke._smoke_apm_executable = lambda: "synthetic-apm"
apm_smoke._source_is_valid = lambda: True
apm_smoke._smoke_sources = smoke_sources
sys.argv = ["apm_smoke", "--session"]
raise SystemExit(apm_smoke.main())
"""

_NESTED_VERIFIER_PROGRAM = """
import sys

from scripts import verify

child = (
    "from scripts.workload import hold_workload\\n"
    "with hold_workload(wait_seconds=0):\\n"
    "    print('NESTED_VERIFIER_ENTERED')\\n"
)
verify._CHECKS = {"tests": (sys.executable, "-c", child)}
sys.argv = ["verify.py", "tests"]
raise SystemExit(verify.main())
"""

_OWNER_EXIT_PROGRAM = """
from pathlib import Path
import subprocess
import sys

from scripts import workload

child_program = (
    "from filelock import FileLock\\n"
    "from scripts.workload import hold_workload\\n"
    "import sys\\n"
    "with hold_workload():\\n"
    "    print('CHILD_WORKLOAD_ENTERED', flush=True)\\n"
    "    with FileLock(sys.argv[1], timeout=120):\\n"
    "        pass\\n"
)
with workload.hold_workload(lock_path=Path(sys.argv[1])):
    child = subprocess.Popen(
        [sys.executable, "-B", "-u", "-c", child_program, sys.argv[2]],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    assert child.stdout is not None
    ready = child.stdout.readline().strip()
    if ready != "CHILD_WORKLOAD_ENTERED":
        raise RuntimeError(f"Child failed to enter its workload: {ready}")
    print("OWNER_SCOPE_EXITING", flush=True)
print("OWNER_SCOPE_EXITED", flush=True)
raise SystemExit(child.wait(timeout=120))
"""


def _start_child(
    role: str,
    *,
    directory: Path,
    environment: dict[str, str],
    children: list[subprocess.Popen[str]],
) -> subprocess.Popen[str]:
    child = subprocess.Popen(  # noqa: S603 - fixed interpreter and synthetic code
        [
            sys.executable,
            "-B",
            "-u",
            "-c",
            _CHILD_PROGRAM,
            str(directory),
            role,
            str(_RELEASE_TIMEOUT_SECONDS),
        ],
        cwd=_ROOT,
        env=environment,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    children.append(child)
    return child


def _read_until(child: subprocess.Popen[str], signal: str) -> str:
    stream = child.stdout
    assert stream is not None, "Smoke child stdout must be captured"
    lines: list[str] = []
    for line in stream:
        lines.append(line)
        if line.rstrip("\r\n").endswith(signal):
            return "".join(lines)
    pytest.fail(
        f"Smoke child {child.pid} closed output before {signal} "
        f"(exit {child.poll()}):\n{''.join(lines)}"
    )


def _expect_signal(result: Future[str], *, description: str) -> str:
    try:
        return result.result(timeout=_SIGNAL_TIMEOUT_SECONDS)
    except TimeoutError:
        pytest.fail(
            f"Timed out waiting for {description} after {_SIGNAL_TIMEOUT_SECONDS}s"
        )


def _assert_no_early_entry(
    result: Future[str], *, description: str = "Second smoke"
) -> None:
    try:
        output = result.result(timeout=_OBSERVATION_SECONDS)
    except TimeoutError:
        return
    pytest.fail(
        f"{description} proceeded before the first workload was released:\n{output}"
    )


def _assert_succeeded(child: subprocess.Popen[str], *, role: str, prior: str) -> None:
    try:
        output, _ = child.communicate(timeout=_EXIT_TIMEOUT_SECONDS)
    except subprocess.TimeoutExpired:
        pytest.fail(f"{role} smoke did not finish within {_EXIT_TIMEOUT_SECONDS}s")
    assert child.returncode == 0, (
        f"{role} smoke exited {child.returncode} instead of 0:\n{prior}{output}"
    )


def _release_and_reap(gate: FileLock, children: list[subprocess.Popen[str]]) -> None:
    try:
        gate.release()
    finally:
        for child in children:
            try:
                child.wait(timeout=_CLEANUP_TIMEOUT_SECONDS)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait(timeout=_CLEANUP_TIMEOUT_SECONDS)


def _close_outputs(children: list[subprocess.Popen[str]]) -> None:
    for child in children:
        if child.stdout is not None:
            child.stdout.close()


def test_independent_smoke_sessions_wait_then_both_complete(tmp_path: Path) -> None:
    environment = os.environ | {key: str(tmp_path) for key in ("TMPDIR", "TMP", "TEMP")}
    environment.pop("AGENT_KIT_WORKLOAD_LEASE", None)
    children: list[subprocess.Popen[str]] = []
    gate = FileLock(tmp_path / "fake-release.lock")
    with ExitStack() as stack:
        stack.callback(_close_outputs, children)
        reader = stack.enter_context(ThreadPoolExecutor(max_workers=1))
        gate.acquire(timeout=_SIGNAL_TIMEOUT_SECONDS)
        stack.callback(_release_and_reap, gate, children)

        first = _start_child(
            "first", directory=tmp_path, environment=environment, children=children
        )
        first_output = _expect_signal(
            reader.submit(_read_until, first, "FAKE_SMOKE_ENTERED"),
            description="the first smoke to enter its expensive section",
        )
        assert first.poll() is None, "First smoke exited before release"

        second = _start_child(
            "second", directory=tmp_path, environment=environment, children=children
        )
        second_output = _expect_signal(
            reader.submit(_read_until, second, "FAKE_SMOKE_READY"),
            description="the second smoke to be ready before main",
        )
        second_entry = reader.submit(_read_until, second, "FAKE_SMOKE_ENTERED")
        _assert_no_early_entry(second_entry)
        assert first.poll() is None, "First smoke exited while its release was held"
        assert second.poll() is None, "Second smoke exited instead of waiting"

        gate.release()
        second_output += _expect_signal(
            second_entry, description="the second smoke to enter after release"
        )
        _assert_succeeded(first, role="First", prior=first_output)
        _assert_succeeded(second, role="Second", prior=second_output)
        assert not (tmp_path / "overlap").exists(), (
            "Second smoke entered before the first finished its expensive section"
        )


def test_verification_waits_for_an_independent_workload(tmp_path: Path) -> None:
    environment = os.environ | {key: str(tmp_path) for key in ("TMPDIR", "TMP", "TEMP")}
    environment.pop("AGENT_KIT_WORKLOAD_LEASE", None)
    lock_path = tmp_path / workload.LOCK_PATH.name
    gate = FileLock(lock_path)
    children: list[subprocess.Popen[str]] = []
    with ExitStack() as stack:
        stack.callback(_close_outputs, children)
        reader = stack.enter_context(ThreadPoolExecutor(max_workers=1))
        gate.acquire(timeout=_SIGNAL_TIMEOUT_SECONDS)
        stack.callback(_release_and_reap, gate, children)
        child = subprocess.Popen(  # noqa: S603 - fixed repository verifier and gate
            [sys.executable, "-B", "-u", str(_ROOT / "scripts" / "verify.py"), "lock"],
            cwd=_ROOT,
            env=environment,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        children.append(child)
        output = _expect_signal(
            reader.submit(_read_until, child, f"to finish (lock: {lock_path})."),
            description="the verifier to report the held workload slot",
        )
        assert child.poll() is None, "Verifier exited instead of waiting"
        gate.release()
        _assert_succeeded(child, role="Verifier", prior=output)


def test_verification_passes_its_slot_to_a_nested_gate(tmp_path: Path) -> None:
    with workload.hold_workload(lock_path=tmp_path / "workload.lock", wait_seconds=0):
        result = subprocess.run(  # noqa: S603 - fixed interpreter and synthetic code
            [sys.executable, "-B", "-c", _NESTED_VERIFIER_PROGRAM],
            cwd=_ROOT,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=_NESTED_CHILD_TIMEOUT_SECONDS,
            check=False,
        )

    assert result.returncode == 0, result.stdout + result.stderr
    assert "NESTED_VERIFIER_ENTERED" in result.stdout


def test_owner_waits_for_an_admitted_child_before_releasing(tmp_path: Path) -> None:
    gate = FileLock(tmp_path / "fake-release.lock")
    children: list[subprocess.Popen[str]] = []
    with ExitStack() as stack:
        stack.callback(_close_outputs, children)
        reader = stack.enter_context(ThreadPoolExecutor(max_workers=1))
        gate.acquire(timeout=_SIGNAL_TIMEOUT_SECONDS)
        stack.callback(_release_and_reap, gate, children)
        owner = subprocess.Popen(  # noqa: S603 - fixed interpreter and synthetic code
            [
                sys.executable,
                "-B",
                "-u",
                "-c",
                _OWNER_EXIT_PROGRAM,
                str(tmp_path / "workload.lock"),
                str(tmp_path / "fake-release.lock"),
            ],
            cwd=_ROOT,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        children.append(owner)
        output = _expect_signal(
            reader.submit(_read_until, owner, "OWNER_SCOPE_EXITING"),
            description="the owner to begin exiting with an admitted child",
        )
        exited = reader.submit(_read_until, owner, "OWNER_SCOPE_EXITED")
        _assert_no_early_entry(exited, description="Parent owner")
        assert owner.poll() is None, "Owner exited while its child was still active"

        gate.release()
        output += _expect_signal(
            exited, description="the owner to exit after its child"
        )
        _assert_succeeded(owner, role="Owner", prior=output)


def test_nested_smoke_reuses_the_enclosing_workload_slot(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    lock_path = tmp_path / "workload.lock"
    completed = tmp_path / "smoke-completed"

    def smoke_sources(**_kwargs: object) -> int:
        completed.touch()
        return 0

    monkeypatch.setattr(sys, "argv", ["apm_smoke", "--session"])
    monkeypatch.setattr(apm_smoke, "_smoke_apm_executable", lambda: "synthetic-apm")
    monkeypatch.setattr(apm_smoke, "_source_is_valid", lambda: True)
    monkeypatch.setattr(apm_smoke, "_smoke_sources", smoke_sources)
    monkeypatch.setattr(
        apm_smoke,
        "hold_workload",
        lambda: workload.hold_workload(lock_path=lock_path, wait_seconds=0),
    )

    with (
        patch.dict(os.environ),
        workload.hold_workload(lock_path=lock_path, wait_seconds=0),
    ):
        assert apm_smoke.main() == 0, "Nested smoke must reuse the held workload slot"
        assert completed.is_file(), "Nested smoke must execute its source work"


def test_child_smoke_reuses_the_parent_workload_slot(tmp_path: Path) -> None:
    lock_path = tmp_path / "workload.lock"
    completed = tmp_path / "child-smoke-completed"

    with (
        patch.dict(os.environ),
        workload.hold_workload(lock_path=lock_path, wait_seconds=0),
    ):
        result = subprocess.run(  # noqa: S603 - fixed interpreter and synthetic code
            [
                sys.executable,
                "-B",
                "-c",
                _NESTED_CHILD_PROGRAM,
                str(lock_path),
                str(completed),
            ],
            cwd=_ROOT,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=_NESTED_CHILD_TIMEOUT_SECONDS,
            check=False,
        )
        exit_code = result.returncode
        assert exit_code == 0, (
            "Nested child smoke must reuse the parent's held workload slot; "
            f"exit {exit_code}\nstdout:\n{result.stdout}\nstderr:\n{result.stderr}"
        )
        assert completed.is_file(), "Nested child smoke must execute its source work"


def test_sibling_smokes_serialize_across_temp_directories(tmp_path: Path) -> None:
    other_temp = tmp_path / "other-temp"
    other_temp.mkdir()
    temp_names = ("TMPDIR", "TMP", "TEMP")
    parent_temp = {key: str(tmp_path) for key in temp_names}
    children: list[subprocess.Popen[str]] = []
    gate = FileLock(tmp_path / "fake-release.lock")

    with (
        patch.dict(os.environ, parent_temp),
        workload.hold_workload(
            lock_path=tmp_path / workload.LOCK_PATH.name, wait_seconds=0
        ),
        ExitStack() as stack,
    ):
        stack.callback(_close_outputs, children)
        reader = stack.enter_context(ThreadPoolExecutor(max_workers=1))
        gate.acquire(timeout=_SIGNAL_TIMEOUT_SECONDS)
        stack.callback(_release_and_reap, gate, children)

        first_environment = os.environ | {key: str(other_temp) for key in temp_names}
        first = _start_child(
            "first",
            directory=tmp_path,
            environment=first_environment,
            children=children,
        )
        first_output = _expect_signal(
            reader.submit(_read_until, first, "FAKE_SMOKE_ENTERED"),
            description="the first sibling to enter its expensive section",
        )
        assert first.poll() is None, "First sibling exited before release"

        second = _start_child(
            "second",
            directory=tmp_path,
            environment=os.environ.copy(),
            children=children,
        )
        second_output = _expect_signal(
            reader.submit(_read_until, second, "FAKE_SMOKE_READY"),
            description="the second sibling to be ready before main",
        )
        second_entry = reader.submit(_read_until, second, "FAKE_SMOKE_ENTERED")
        _assert_no_early_entry(second_entry)
        assert first.poll() is None, "First sibling exited while its release was held"
        assert second.poll() is None, "Second sibling exited instead of waiting"

        gate.release()
        second_output += _expect_signal(
            second_entry, description="the second sibling to enter after release"
        )
        _assert_succeeded(first, role="First sibling", prior=first_output)
        _assert_succeeded(second, role="Second sibling", prior=second_output)
        assert not (tmp_path / "overlap").exists(), (
            "Second sibling entered before the first finished its expensive section"
        )


def test_stale_owner_lease_cannot_bypass_an_independent_lock(tmp_path: Path) -> None:
    lock_path = tmp_path / "workload.lock"
    lease_variable = "AGENT_KIT_WORKLOAD_LEASE"
    environment = os.environ | {key: str(tmp_path) for key in ("TMPDIR", "TMP", "TEMP")}
    # The crashing owner must start its own private scope.
    environment.pop(lease_variable, None)

    owner_program = """
import os
from pathlib import Path
import sys

from scripts import workload

with workload.hold_workload(lock_path=Path(sys.argv[1]), wait_seconds=0):
    print(os.environ["AGENT_KIT_WORKLOAD_LEASE"], flush=True)
    os._exit(0)
"""
    contender_program = """
from pathlib import Path
import sys

from scripts import workload

with workload.hold_workload(lock_path=Path(sys.argv[1]), wait_seconds=0):
    print("STALE_WORKLOAD_ENTERED", flush=True)
"""

    def run_child(
        program: str, *, child_environment: dict[str, str]
    ) -> subprocess.CompletedProcess[str]:
        return subprocess.run(  # noqa: S603 - fixed interpreter and synthetic code
            [sys.executable, "-B", "-u", "-c", program, str(lock_path)],
            cwd=_ROOT,
            env=child_environment,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=_NESTED_CHILD_TIMEOUT_SECONDS,
            check=False,
        )

    owner = run_child(owner_program, child_environment=environment)
    assert owner.returncode == 0, (
        f"Crashing owner did not exit successfully:\n{owner.stdout}\n{owner.stderr}"
    )
    owner_lines = owner.stdout.splitlines()
    assert owner_lines, f"Crashing owner did not print a lease:\n{owner.stderr}"
    stale_lease = owner_lines[-1]
    assert stale_lease, "Crashing owner printed an empty workload lease"
    stale_environment = environment | {lease_variable: stale_lease}

    with FileLock(lock_path, timeout=0):
        blocked = run_child(contender_program, child_environment=stale_environment)
        assert blocked.returncode != 0, (
            f"Stale lease bypassed the held lock:\n{blocked.stdout}\n{blocked.stderr}"
        )
        assert "STALE_WORKLOAD_ENTERED" not in blocked.stdout, (
            "Stale lease entered while an independent workload held the lock"
        )
        assert "WorkloadTimeoutError" in blocked.stderr, (
            f"Expected a workload timeout, not another failure:\n{blocked.stderr}"
        )

    retry = run_child(contender_program, child_environment=stale_environment)
    assert retry.returncode == 0, (
        f"Stale lease did not acquire the released lock:\n{retry.stdout}\n{retry.stderr}"
    )
    assert "STALE_WORKLOAD_ENTERED" in retry.stdout.splitlines(), (
        "Retry exited without entering the released workload"
    )
