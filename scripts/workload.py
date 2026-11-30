"""Coordinate resource-intensive maintainer commands across local sessions."""

from collections.abc import Generator, Mapping
from contextlib import ExitStack, closing, contextmanager
from contextvars import ContextVar
import ctypes
import json
import math
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
import time
from typing import Final
from uuid import UUID, uuid4

from filelock import FileLock, Timeout

_OWNER = "" if sys.platform == "win32" else f"-{os.getuid()}"
LOCK_PATH: Final[Path] = Path(tempfile.gettempdir()) / f"agent-kit-pytest{_OWNER}.lock"
WAIT_SECONDS: Final[int] = 1800
TEST_WORKERS_ENV: Final[str] = "AGENT_KIT_TEST_WORKERS"
# Child tools that honor a thread setting default to this many threads locally.
_LOCAL_THREAD_LIMIT = 2
# A local worker plus its Bicep, Terraform, uv and Copier children can peak near
# this much RAM. Oversubscribing memory pages the editor out and fails new child
# processes on Windows with WinError 1455 (paging file too small).
_GB_PER_LOCAL_WORKER = 4
_GB = 1 << 30
_UNKNOWN_MEMORY_WORKERS = 2
_MIN_LOCAL_WORKERS = 2
_POLL_SECONDS = 1.0
_LOCK_MODE = 0o600
_LOCAL_THREAD_VARIABLES = ("GOMAXPROCS", "RAYON_NUM_THREADS")
_LEASE_ENV = "AGENT_KIT_WORKLOAD_LEASE"
_INHERITED_LEASE = os.environ.get(_LEASE_ENV)
_HELD = ContextVar[tuple[tuple[Path, FileLock, int], ...]]("workload_locks", default=())


class _MemoryStatus(ctypes.Structure):
    _fields_ = (
        ("length", ctypes.c_ulong),
        ("memory_load", ctypes.c_ulong),
        ("total_physical", ctypes.c_ulonglong),
        ("available_physical", ctypes.c_ulonglong),
        ("total_page_file", ctypes.c_ulonglong),
        ("available_page_file", ctypes.c_ulonglong),
        ("total_virtual", ctypes.c_ulonglong),
        ("available_virtual", ctypes.c_ulonglong),
        ("available_extended_virtual", ctypes.c_ulonglong),
    )


def physical_memory_bytes() -> int | None:
    """Return the installed physical memory, or ``None`` when it cannot be read."""
    if sys.platform == "win32":
        status = _MemoryStatus()
        status.length = ctypes.sizeof(_MemoryStatus)
        if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
            return None
        return int(status.total_physical)
    try:
        return os.sysconf("SC_PHYS_PAGES") * os.sysconf("SC_PAGE_SIZE")
    except (AttributeError, OSError, ValueError):
        return None


def worker_count(
    *, cpus: int | None, memory_bytes: int | None, environ: Mapping[str, str]
) -> int:
    """Return the pytest worker count for this machine.

    ``AGENT_KIT_TEST_WORKERS`` wins when set. CI runners are dedicated, so they use
    every CPU. Local runs leave one CPU for the editor and budget memory per
    worker; without a memory reading they fall back to two workers.

    Raises:
        ValueError: ``AGENT_KIT_TEST_WORKERS`` is not a positive integer.
    """
    override = environ.get(TEST_WORKERS_ENV)
    if override is not None:
        if not override.isdigit() or int(override) < 1:
            message = f"{TEST_WORKERS_ENV} must be a positive integer, not {override!r}"
            raise ValueError(message)
        return int(override)
    available = cpus or 1
    if environ.get("CI") == "true":
        return available
    if memory_bytes is None:
        return min(_UNKNOWN_MEMORY_WORKERS, available)
    budget = min(available - 1, memory_bytes // (_GB_PER_LOCAL_WORKER * _GB))
    return min(available, max(_MIN_LOCAL_WORKERS, budget))


class WorkloadError(RuntimeError):
    """Report a failure to coordinate the shared local workload slot."""


class WorkloadTimeoutError(WorkloadError):
    """Report a workload that could not obtain the shared local slot."""


def _acquire(lock_path: Path, *, wait_seconds: float) -> FileLock:
    try:
        lock = FileLock(
            lock_path,
            mode=_LOCK_MODE,
            fallback_to_soft=False,
            preserve_lock_file=True,
        )
        try:
            lock.acquire(timeout=0)
        except Timeout:
            sys.stderr.write(
                f"Waiting up to {wait_seconds:.0f} s for another Agent Kit workload "
                f"to finish (lock: {lock_path}).\n"
            )
            try:
                lock.acquire(timeout=wait_seconds, poll_interval=_POLL_SECONDS)
            except Timeout as error:
                message = (
                    f"Another Agent Kit workload still holds {lock_path} after "
                    f"{wait_seconds:.0f} s; let it finish or ask its owner to stop "
                    "it, then retry."
                )
                raise WorkloadTimeoutError(message) from error
    except OSError as error:
        message = f"Unable to acquire Agent Kit workload lock {lock_path}: {error}"
        raise WorkloadError(message) from error
    return lock


def _lease_path(lock_path: Path, nonce: str) -> Path:
    return lock_path.with_name(f"{lock_path.name}.{nonce}.db")


def _child_path(lock_path: Path, nonce: str) -> Path:
    return lock_path.with_name(f"{lock_path.name}.{nonce}.child.lock")


def _valid_nonce(nonce: str | None) -> bool:
    if nonce is None:
        return False
    try:
        return UUID(nonce).hex == nonce
    except ValueError:
        return False


def _inherited_scope() -> tuple[Path, str] | None:
    if _INHERITED_LEASE is None:
        return None
    message = f"Invalid {_LEASE_ENV}; clear it and retry"
    try:
        data: object = json.loads(_INHERITED_LEASE)
    except json.JSONDecodeError as error:
        raise WorkloadError(message) from error
    if not isinstance(data, dict):
        raise WorkloadError(message)
    path = data.get("path")
    nonce = data.get("nonce")
    if not isinstance(path, str) or not isinstance(nonce, str):
        raise WorkloadError(message)
    if not Path(path).is_absolute() or not _valid_nonce(nonce):
        raise WorkloadError(message)
    return Path(path), nonce


def _lease_is_live(path: Path) -> bool:
    try:
        with closing(
            sqlite3.connect(f"{path.as_uri()}?mode=ro", uri=True, timeout=0)
        ) as db:
            db.execute("SELECT name FROM sqlite_master LIMIT 1").fetchone()
    except sqlite3.OperationalError as error:
        if error.sqlite_errorcode == sqlite3.SQLITE_BUSY:
            return True
        if error.sqlite_errorcode == sqlite3.SQLITE_CANTOPEN:
            try:
                path.stat()
            except FileNotFoundError:
                return False
        message = f"Unable to validate Agent Kit workload lease {path}: {error}"
        raise WorkloadError(message) from error
    except sqlite3.Error as error:
        message = f"Unable to validate Agent Kit workload lease {path}: {error}"
        raise WorkloadError(message) from error
    return False


def _acquire_scope(
    lock_path: Path, *, nonce: str | None, wait_seconds: float
) -> FileLock:
    if nonce is None:
        return _acquire(lock_path, wait_seconds=wait_seconds)
    started = time.monotonic()
    child = _acquire(_child_path(lock_path, nonce), wait_seconds=wait_seconds)
    live = False
    try:
        live = _lease_is_live(_lease_path(lock_path, nonce))
    finally:
        if not live:
            child.release()
    if live:
        return child
    remaining = max(0.0, wait_seconds - (time.monotonic() - started))
    return _acquire(lock_path, wait_seconds=remaining)


def _remove_retired(path: Path) -> None:
    try:
        path.unlink(missing_ok=True)
    except OSError as error:
        sys.stderr.write(f"Could not remove retired workload file {path}: {error}\n")


def _start_transaction(db: sqlite3.Connection, *, path: Path) -> None:
    mode = db.execute("PRAGMA journal_mode=DELETE").fetchone()
    if mode != ("delete",):
        message = f"Agent Kit workload lease {path} cannot use rollback mode"
        raise WorkloadError(message)
    db.execute("BEGIN EXCLUSIVE")


def _open_lease(path: Path) -> sqlite3.Connection:
    try:
        descriptor = os.open(path, os.O_CREAT | os.O_EXCL | os.O_RDWR, _LOCK_MODE)
        os.close(descriptor)
    except OSError as error:
        message = f"Unable to create Agent Kit workload lease {path}: {error}"
        raise WorkloadError(message) from error
    try:
        db = sqlite3.connect(path, isolation_level=None, timeout=0)
        try:
            _start_transaction(db, path=path)
        except (sqlite3.Error, WorkloadError):
            db.close()
            raise
    except sqlite3.Error as error:
        _remove_retired(path)
        message = f"Unable to create Agent Kit workload lease {path}: {error}"
        raise WorkloadError(message) from error
    except WorkloadError:
        _remove_retired(path)
        raise
    return db


def _finish_lease(
    lock_path: Path, nonce: str, db: sqlite3.Connection, *, wait_seconds: float
) -> None:
    child_path = _child_path(lock_path, nonce)
    child: FileLock | None = None
    try:
        child = _acquire(child_path, wait_seconds=wait_seconds)
    finally:
        try:
            db.close()
        finally:
            _remove_retired(_lease_path(lock_path, nonce))
            if child is not None:
                child.release()
                _remove_retired(child_path)


def _active_path(
    held: tuple[tuple[Path, FileLock, int], ...], *, path: Path | None = None
) -> Path | None:
    pid = os.getpid()
    for held_path, held_lock, holder in reversed(held):
        if holder != pid or not held_lock.is_locked:
            continue
        if path is None or held_path == path:
            return held_path
    return None


def _restore_environment(previous: str | None) -> None:
    if previous is None:
        os.environ.pop(_LEASE_ENV, None)
    else:
        os.environ[_LEASE_ENV] = previous


def _restore_thread_default(name: str, value: str) -> None:
    if os.environ.get(name) == value:
        del os.environ[name]


def _limit_local_threads(stack: ExitStack) -> None:
    if os.environ.get("CI") == "true":
        return
    limit = str(min(_LOCAL_THREAD_LIMIT, os.cpu_count() or 1))
    for name in _LOCAL_THREAD_VARIABLES:
        if name not in os.environ:
            os.environ[name] = limit
            stack.callback(_restore_thread_default, name, limit)


@contextmanager
def hold_workload(
    *, lock_path: Path | None = None, wait_seconds: float = WAIT_SECONDS
) -> Generator[None]:
    """Hold the per-user slot, including cooperating nested subprocesses."""
    if not math.isfinite(wait_seconds) or wait_seconds < 0:
        message = "Workload wait must be a finite, non-negative number of seconds"
        raise ValueError(message)
    with ExitStack() as stack:
        _limit_local_threads(stack)
        parent = _inherited_scope()
        held = _HELD.get()
        if lock_path is None:
            lock_path = _active_path(held)
        if lock_path is None:
            lock_path = parent[0] if parent is not None else LOCK_PATH
        lock_path = lock_path.absolute()
        if _active_path(held, path=lock_path) is not None:
            yield
            return
        parent_nonce = (
            parent[1] if parent is not None and parent[0] == lock_path else None
        )
        lock = _acquire_scope(lock_path, nonce=parent_nonce, wait_seconds=wait_seconds)
        stack.callback(lock.release)
        nonce = uuid4().hex
        db = _open_lease(_lease_path(lock_path, nonce))
        stack.callback(_finish_lease, lock_path, nonce, db, wait_seconds=wait_seconds)
        previous = os.environ.get(_LEASE_ENV)
        os.environ[_LEASE_ENV] = json.dumps({"path": str(lock_path), "nonce": nonce})
        stack.callback(_restore_environment, previous)
        token = _HELD.set((*held, (lock_path, lock, os.getpid())))
        stack.callback(_HELD.reset, token)
        yield
