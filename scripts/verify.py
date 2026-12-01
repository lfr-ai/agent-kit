"""Run repository-owned check commands without changing input files.

``all`` checks the lock first, then runs the read-only static gates in parallel and
prints results as gates finish, followed by a registry-order timing summary. Tests run last,
only after every static gate passes, to avoid competing with those gates.
``static`` runs only the parallel static gates; the pre-push hook uses it so pushes
and CI share one gate registry.
"""

import argparse
from collections.abc import Mapping
from concurrent.futures import ThreadPoolExecutor, as_completed
import contextlib
from dataclasses import dataclass
import io
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import threading
import time

# Task invokes this file directly; sibling maintainer modules use package imports.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from agent_kit.infrastructure.apm import APM_ENVIRONMENT_FLAGS
from scripts.workload import (
    WAIT_SECONDS,
    WorkloadError,
    hold_workload,
    physical_memory_bytes,
    worker_count,
)

_ROOT = Path(__file__).resolve().parent.parent
_PYTHON = sys.executable
_ALL = "all"  # pseudo-gate: every deterministic check in declaration order
_STATIC = "static"  # pseudo-gate: parallel read-only gates without lock/tests
_FIRST = "lock"
_LAST = "tests"
# A gate that exceeds its bound is reported as failed instead of hanging the loop.
_GATE_TIMEOUT_SECONDS = 900
# pytest stops itself first so failures, counts and durations still print; coverage
# does not report on that interrupt. Workers check the deadline between tests, so
# the margin covers one per-test timeout plus collection. Local runs allow twice
# the CI time because they keep headroom for the editor and may have few workers.
_TESTS_SESSION_TIMEOUT_SECONDS = 4500 if os.environ.get("CI") == "true" else 9000
_TESTS_SUMMARY_MARGIN_SECONDS = 900
# pytest's session clock starts after its workload-slot wait, so allow that time too.
_TESTS_RUN_LOCK_WAIT_SECONDS = WAIT_SECONDS
_TESTS_TIMEOUT_SECONDS = (
    _TESTS_SESSION_TIMEOUT_SECONDS
    + _TESTS_SUMMARY_MARGIN_SECONDS
    + _TESTS_RUN_LOCK_WAIT_SECONDS
)
# List the slowest tests on every run so suite-time regressions stay visible.
_SLOWEST_TESTS_REPORTED = 25
_SLOW_TEST_REPORT_SECONDS = 5
# Dedicated CI runners use every CPU; local runs leave headroom for the editor.
try:
    _WORKERS = worker_count(
        cpus=os.cpu_count(), memory_bytes=physical_memory_bytes(), environ=os.environ
    )
except ValueError as _error:
    raise SystemExit(str(_error)) from None
_DRAIN_SECONDS = 10
# Column widths of the static-gate summary table.
_SUMMARY_GATE_WIDTH = 14
_SUMMARY_STATUS_WIDTH = 12
_SUMMARY_SECONDS_WIDTH = 7
_running: set[subprocess.Popen[str]] = set()
_RUNNING_LOCK = threading.Lock()
_TASKKILL = Path(os.environ.get("SYSTEMROOT", r"C:\Windows")) / "System32/taskkill.exe"
# Windows sets these to the synced roots of personal and work OneDrive accounts.
_SYNC_ROOT_VARIABLES = ("OneDrive", "OneDriveCommercial", "OneDriveConsumer")
_CHECKS = {
    "lock": ("uv", "lock", "--check"),
    "format": (_PYTHON, "-m", "ruff", "format", "--check"),
    "lint": (_PYTHON, "-m", "ruff", "check"),
    "types": (_PYTHON, "-m", "ty", "check"),
    "architecture": ("lint-imports",),
    "source": (_PYTHON, "-m", "scripts.checks.source"),
    "profiles": (_PYTHON, "scripts/build_profiles.py"),
    "native": (_PYTHON, "-m", "scripts.checks.native"),
    "roles": (_PYTHON, "-m", "scripts.render_native"),
    # Capability coverage against .agents/agentic-setup/coverage.json; the tests
    # gate owns code coverage through --cov.
    "coverage": (_PYTHON, "-m", "scripts.checks.coverage"),
    "conventions": (_PYTHON, "-m", "scripts.checks.conventions"),
    "suppressions": (_PYTHON, "-m", "scripts.checks.suppressions"),
    "governance": (_PYTHON, "-m", "scripts.checks.governance"),
    "delivery": (
        _PYTHON,
        "packages/delivery/check.py",
        "--workflow-root",
        ".github/workflows",
    ),
    "licenses": (
        _PYTHON,
        "packages/shared/.apm/skills/kit-agent-runtime/assets/license_guard.py",
        "--allowlist",
        "license-allowlist.json",
    ),
    "pins": (
        _PYTHON,
        "packages/shared/.apm/skills/kit-verify-change/assets/check_pins.py",
        "--root",
        ".",
    ),
    "drift": ("apm", "audit", "--ci", "--policy", "./apm-policy.yml", "--no-fail-fast"),
    "docs": (_PYTHON, "-m", "scripts.checks.docs"),
    "tests": (
        _PYTHON,
        "-m",
        "pytest",
        # The same count that tests/conftest.py gives -n auto, stated explicitly.
        f"--numprocesses={_WORKERS}",
        # Test durations span milliseconds to minutes; idle workers steal queued tests.
        "--dist=worksteal",
        f"--session-timeout={_TESTS_SESSION_TIMEOUT_SECONDS}",
        f"--durations={_SLOWEST_TESTS_REPORTED}",
        f"--durations-min={_SLOW_TEST_REPORT_SECONDS}",
        "--cov",
        "--cov-report=term-missing:skip-covered",
    ),
}
# Network gates are selected explicitly so the default gate stays deterministic.
_NETWORK_CHECKS = {
    "dependencies": (_PYTHON, "scripts/audit_dependencies.py"),
}


def _timeout(name: str) -> int:
    return _TESTS_TIMEOUT_SECONDS if name == _LAST else _GATE_TIMEOUT_SECONDS


class _MissingExecutableError(RuntimeError):
    """Report a gate whose first command word is not on ``PATH``."""


@dataclass(frozen=True, kw_only=True, slots=True)
class _GateResult:
    """Outcome of one captured gate.

    Attributes:
        code (int): Process exit code; ``1`` when the gate could not start.
        output (str): Combined standard output and error of the gate.
        seconds (float): Wall time spent on the gate.
        error (str): Reason the gate never ran; empty when it ran.
    """

    code: int
    output: str
    seconds: float
    error: str = ""


def _command(name: str, command: tuple[str, ...]) -> list[str]:
    """Resolve the gate executable; raise ``_MissingExecutableError`` when absent."""
    executable = shutil.which(command[0])
    if executable is None:
        message = f"{name}: required executable {command[0]} is missing"
        raise _MissingExecutableError(message)
    return [executable, *command[1:]]


def _kill_tree(process: subprocess.Popen[str]) -> None:
    """Kill a gate and its descendants; killing only the child can leave pipes open."""
    if os.name == "nt":
        subprocess.run(  # noqa: S603 - fixed system command, no shell
            [
                str(_TASKKILL),
                "/T",
                "/F",
                "/PID",
                str(process.pid),
            ],
            check=False,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    else:
        with contextlib.suppress(ProcessLookupError):
            os.killpg(process.pid, signal.SIGKILL)
    process.kill()


def _run_gate(
    name: str, resolved: list[str], env: dict[str, str], *, capture: bool
) -> tuple[int, str]:
    """Run one non-interactive gate with its timeout; return code and output."""
    try:
        with _RUNNING_LOCK:
            process = subprocess.Popen(  # noqa: S603 - fixed repository commands, no shell
                resolved,
                cwd=_ROOT,
                # Python gates otherwise write the locale code page into the UTF-8 pipe.
                env=env | {"PYTHONIOENCODING": "utf-8"} if capture else env,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE if capture else None,
                stderr=subprocess.STDOUT if capture else None,
                text=True,
                encoding="utf-8",
                errors="replace",
                # POSIX: a new session lets killpg reach grandchildren; Windows uses taskkill /T.
                start_new_session=os.name != "nt",
            )
            _running.add(process)
    except OSError as error:
        return 1, f"{name}: unable to start {resolved[0]}: {error}\n"
    try:
        output, _ = process.communicate(timeout=_timeout(name))
    except subprocess.TimeoutExpired:
        _kill_tree(process)
        with contextlib.suppress(subprocess.TimeoutExpired):
            process.communicate(timeout=_DRAIN_SECONDS)
        return 1, f"{name}: timed out after {_timeout(name)} s\n"
    except BaseException:
        _kill_tree(process)
        raise
    finally:
        with _RUNNING_LOCK:
            _running.discard(process)
    return process.returncode, output or ""


def _kill_running() -> None:
    """Kill every running gate tree; gates in their own session miss terminal signals."""
    with _RUNNING_LOCK:
        running = list(_running)
    for process in running:
        _kill_tree(process)


def _interrupt(_signum: int, _frame: object) -> None:
    raise KeyboardInterrupt


def _stream(name: str, command: tuple[str, ...], env: dict[str, str]) -> int:
    """Run one gate with inherited output so interactive use stays live."""
    try:
        resolved = _command(name, command)
    except _MissingExecutableError as error:
        sys.stderr.write(f"{error}\n")
        return 1
    sys.stdout.write(f"Gate: {name}\n")
    sys.stdout.flush()
    code, message = _run_gate(name, resolved, env, capture=False)
    sys.stderr.write(message)
    return code


def _captured(name: str, command: tuple[str, ...], env: dict[str, str]) -> _GateResult:
    """Run one gate with captured output; a missing executable becomes its error."""
    started = time.monotonic()
    try:
        resolved = _command(name, command)
    except _MissingExecutableError as error:
        message = str(error)
        return _GateResult(
            code=1, output=f"{message}\n", seconds=_elapsed(started), error=message
        )
    code, output = _run_gate(name, resolved, env, capture=True)
    return _GateResult(code=code, output=output, seconds=_elapsed(started))


def _elapsed(started: float) -> float:
    return time.monotonic() - started


def _run_static(env: dict[str, str]) -> int:
    """Run every read-only static gate in parallel and print a summary."""
    static = [name for name in _CHECKS if name not in {_FIRST, _LAST}]
    workers = min(len(static), _WORKERS)
    pool = ThreadPoolExecutor(max_workers=workers)
    try:
        futures = {
            pool.submit(_captured, name, _CHECKS[name], env): name for name in static
        }
        results: dict[str, _GateResult] = {}
        for future in as_completed(futures):
            name = futures[future]
            result = results[name] = future.result()
            status = f"FAIL ({result.code}) - " if result.code else ""
            sys.stdout.write(f"{status}Gate: {name}\n{result.output}")
            sys.stdout.flush()
    except BaseException:
        pool.shutdown(wait=False, cancel_futures=True)
        _kill_running()
        raise
    pool.shutdown()
    sys.stdout.write("\nSummary:\n")
    for name in static:
        sys.stdout.write(_summary_row(name, results[name]))
    sys.stdout.flush()
    return next((results[name].code for name in static if results[name].code), 0)


def _summary_row(name: str, result: _GateResult) -> str:
    """Return one summary line, followed by the reason a gate never ran."""
    status = "pass" if result.code == 0 else f"FAIL ({result.code})"
    row = (
        f"  {name:<{_SUMMARY_GATE_WIDTH}}{status:<{_SUMMARY_STATUS_WIDTH}}"
        f"{result.seconds:{_SUMMARY_SECONDS_WIDTH}.1f} s"
    )
    return f"{row}  {result.error}\n" if result.error else f"{row}\n"


def _run_all(env: dict[str, str]) -> int:
    """Lock first, static gates in parallel, then tests after a clean static pass."""
    lock_code = _stream(_FIRST, _CHECKS[_FIRST], env)
    if lock_code:
        return lock_code
    static_code = _run_static(env)
    if static_code:
        return static_code
    return _stream(_LAST, _CHECKS[_LAST], env)


def _sync_root_warning(root: Path, env: Mapping[str, str]) -> str | None:
    """Return a move-the-clone warning when ``root`` is inside a OneDrive folder."""
    for variable in _SYNC_ROOT_VARIABLES:
        value = env.get(variable)
        if value and root.is_relative_to(Path(value)):
            return (
                f"warning: {root} is inside OneDrive ({value}); sync and real-time "
                "scanning process every generated file and slow these gates. Move the "
                "clone to a local path such as C:\\dev (see docs/devtools.md).\n"
            )
    return None


def main() -> int:
    """Run one named gate or every deterministic gate and report failures."""
    checks = {**_CHECKS, **_NETWORK_CHECKS}
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "gate", choices=[_ALL, _STATIC, *checks], nargs="?", default=_ALL
    )
    args = parser.parse_args()
    warning = _sync_root_warning(_ROOT, os.environ)
    if warning is not None:
        sys.stderr.write(warning)
    try:
        with hold_workload():
            env = dict(os.environ)
            env.update(APM_ENVIRONMENT_FLAGS)
            if args.gate == _ALL:
                return _run_all(env)
            if args.gate == _STATIC:
                return _run_static(env)
            return _stream(args.gate, checks[args.gate], env)
    except WorkloadError as error:
        sys.stderr.write(f"{error}\n")
        return 1


if __name__ == "__main__":
    # A piped code-page stdout must not crash on replaced gate output.
    if isinstance(sys.stdout, io.TextIOWrapper):
        sys.stdout.reconfigure(errors="replace")
    # Termination becomes KeyboardInterrupt so running gate trees are killed.
    for _signal_name in ("SIGTERM", "SIGHUP"):
        if hasattr(signal, _signal_name):
            signal.signal(getattr(signal, _signal_name), _interrupt)
    raise SystemExit(main())
