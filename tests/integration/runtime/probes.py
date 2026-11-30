"""Run runtime import contracts in a fresh, isolated interpreter."""

import subprocess
import sys

# A fresh interpreter that imports FastAPI or Azure SDKs can take minutes on a loaded,
# real-time-scanned Windows disk; the per-test pytest timeout still bounds the test.
_PROBE_TIMEOUT_SECONDS = 240


def run_isolated(script: str) -> subprocess.CompletedProcess[str]:
    """Run ``script`` under ``python -I`` and return its captured text result."""
    return subprocess.run(  # noqa: S603 - fixed offline interpreter probe
        [sys.executable, "-I", "-c", script],
        check=False,
        capture_output=True,
        text=True,
        timeout=_PROBE_TIMEOUT_SECONDS,
    )
