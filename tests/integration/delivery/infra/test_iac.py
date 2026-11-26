"""Process boundaries of the shared offline IaC harness."""

import os
from pathlib import Path
import subprocess
import sys
import time

import pytest
from tests.integration.delivery.infra import iac

_TIMEOUT_SECONDS = 3
_READY_SECONDS = 60
_CHECK_SECONDS = 30


def _running(pid: int) -> bool:
    if sys.platform == "win32":
        powershell = (
            Path(os.environ["SYSTEMROOT"])
            / "System32/WindowsPowerShell/v1.0/powershell.exe"
        )
        result = subprocess.run(  # noqa: S603 - fixed system executable, fixture PID
            [
                str(powershell),
                "-NoProfile",
                "-NonInteractive",
                "-Command",
                f"if (Get-Process -Id {pid} -ErrorAction SilentlyContinue) {{ exit 1 }}",
            ],
            check=False,
            timeout=_CHECK_SECONDS,
        )
        return result.returncode != 0
    # A reparented zombie is terminated too; Linux may retain it until reaped.
    status = Path(f"/proc/{pid}/stat")
    return status.exists() and status.read_text(encoding="utf-8").split()[2] != "Z"


def test_timeout_stops_plugins_that_hold_the_output_pipes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Like a Terraform provider, the child inherits the tool's output pipes.
    child_pid = tmp_path / "child.pid"
    child = (
        "import os,time; from pathlib import Path; "
        f"Path({str(child_pid)!r}).write_text(str(os.getpid())); time.sleep(300)"
    )
    parent = (
        "import subprocess,sys; "
        f"subprocess.run([sys.executable, '-c', {child!r}], check=True)"
    )
    command = [sys.executable, "-c", parent]
    original_communicate = subprocess.Popen.communicate

    def communicate_when_ready(
        process: subprocess.Popen[str],
        input: str | None = None,  # noqa: A002 - mirrors Popen.communicate
        timeout: float | None = None,
    ) -> tuple[str, str]:
        if process.args == command and timeout == _TIMEOUT_SECONDS:
            deadline = time.monotonic() + _READY_SECONDS
            while not child_pid.exists():
                if process.poll() is not None or time.monotonic() >= deadline:
                    iac._stop_tree(process)
                    pytest.fail("Fixture child did not start within the deadline")
                time.sleep(0.05)
        return original_communicate(process, input, timeout)

    # Exercise descendant cleanup, rather than a race with cold interpreter startup.
    monkeypatch.setattr(subprocess.Popen, "communicate", communicate_when_ready)
    started = time.monotonic()

    with pytest.raises(subprocess.TimeoutExpired):
        iac._complete(command, tmp_path, os.environ, _TIMEOUT_SECONDS)

    assert time.monotonic() - started < _READY_SECONDS + iac._STOP_TIMEOUT_SECONDS
    assert not _running(int(child_pid.read_text(encoding="utf-8")))


@pytest.mark.skipif(sys.platform != "win32", reason="taskkill stops trees on Windows")
def test_hung_taskkill_still_kills_the_tool(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[list[str]] = []

    def hung_taskkill(
        command: list[str], **_: object
    ) -> subprocess.CompletedProcess[str]:
        calls.append(command)
        raise subprocess.TimeoutExpired(command, iac._STOP_TIMEOUT_SECONDS)

    sleeper = [sys.executable, "-c", "import time; time.sleep(300)"]
    with subprocess.Popen(sleeper, text=True) as process:  # noqa: S603 - fixed Python executable runs inline fixture code
        try:
            monkeypatch.setattr(subprocess, "run", hung_taskkill)
            iac._stop_tree(process)
            assert process.wait(timeout=_CHECK_SECONDS) != 0
        finally:
            process.kill()
    assert [command[0] for command in calls] == [str(iac._TASKKILL)]
