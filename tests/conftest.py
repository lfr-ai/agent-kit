"""Shared source-tree fixtures, suite markers, run lock and fast-tier time budget."""

from __future__ import annotations

from contextlib import AbstractContextManager
from dataclasses import dataclass
import json
import os
from pathlib import Path

import pytest
from scripts.workload import (
    WorkloadError,
    hold_workload,
    physical_memory_bytes,
    worker_count,
)

_SUITES = ("unit", "property", "guards", "integration")
_RUN_LOCK = pytest.StashKey[AbstractContextManager[None]]()
# Options that only report and never run tests, so they must not queue.
_QUERY_OPTIONS = (
    "collectonly",
    "help",
    "markers",
    "showfixtures",
    "show_fixtures_per_test",
)
# Unmarked fast-tier tests must stay under this setup, call and teardown total; slower
# tests belong in the slow tier or need fewer process launches. CI fails over budget.
_FAST_TIERS = ("unit", "property", "guards")
_FAST_TIER_BUDGET_SECONDS = 60.0


@dataclass(frozen=True, slots=True, kw_only=True)
class LiveFailures:
    """Name failed tests as they finish; pytest still owns the final traceback."""

    terminal: pytest.TerminalReporter

    def pytest_runtest_logreport(self, report: pytest.TestReport) -> None:
        """Print the failing node and phase without expanding passing test output."""
        if report.failed:
            self.terminal.write_line(
                f"FAILED ({report.when}): {report.nodeid}", red=True
            )
            self.terminal.flush()


def pytest_sessionstart(session: pytest.Session) -> None:
    """Add live failure names to the controller's compact progress display."""
    config = session.config
    terminal = config.pluginmanager.get_plugin("terminalreporter")
    if hasattr(config, "workerinput"):
        return
    compact = config.get_verbosity(pytest.Config.VERBOSITY_TEST_CASES) <= 0
    if compact and isinstance(terminal, pytest.TerminalReporter):
        config.pluginmanager.register(LiveFailures(terminal=terminal))


class FastTierBudget:
    """Report fast-tier tests over budget and fail an enforcing run that has them."""

    def __init__(self, *, enforce: bool) -> None:
        self._enforce = enforce
        self._seconds: dict[str, float] = {}

    def pytest_runtest_logreport(self, report: pytest.TestReport) -> None:
        """Add each setup, call and teardown phase to its fast-tier test total."""
        keywords = report.keywords
        if "slow" in keywords or not any(tier in keywords for tier in _FAST_TIERS):
            return
        total = self._seconds.get(report.nodeid, 0.0) + report.duration
        self._seconds[report.nodeid] = total

    def over_budget(self) -> dict[str, float]:
        """Return fast-tier tests over budget, slowest first."""
        over = (
            (nodeid, seconds)
            for nodeid, seconds in self._seconds.items()
            if seconds > _FAST_TIER_BUDGET_SECONDS
        )
        return dict(sorted(over, key=lambda entry: entry[1], reverse=True))

    def exit_status(self, status: int) -> int:
        """Return ``status``, or a test failure for a passing enforcing run over budget."""
        if self._enforce and status == pytest.ExitCode.OK and self.over_budget():
            return pytest.ExitCode.TESTS_FAILED
        return status

    def report(self) -> list[str]:
        """Return a section title and one line per test over budget, or nothing."""
        over = self.over_budget()
        if not over:
            return []
        mode = "fails this run" if self._enforce else "fails on CI"
        return [
            f"fast-tier budget {_FAST_TIER_BUDGET_SECONDS:.0f} s ({mode})",
            *(f"{seconds:8.1f} s  {nodeid}" for nodeid, seconds in over.items()),
            "Mark each test slow or batch its process launches (tests/README.md).",
        ]

    def pytest_sessionfinish(self, session: pytest.Session) -> None:
        """Fail an otherwise passing enforcing run that has tests over budget."""
        session.exitstatus = self.exit_status(session.exitstatus)

    def pytest_terminal_summary(
        self, terminalreporter: pytest.TerminalReporter
    ) -> None:
        """Print the over-budget report after the test summary."""
        report = self.report()
        if report:
            title, *lines = report
            terminalreporter.section(title)
            for line in lines:
                terminalreporter.write_line(line)


@pytest.hookimpl(tryfirst=True)
def pytest_configure(config: pytest.Config) -> None:
    """Install the run lock and fast-tier budget on the controller; workers need neither."""
    if hasattr(config, "workerinput"):
        return
    config.pluginmanager.register(
        FastTierBudget(enforce=os.environ.get("CI") == "true"), "fast-tier-budget"
    )
    hold_run_lock(config)


@pytest.hookimpl(optionalhook=True)
def pytest_xdist_auto_num_workers() -> int:
    """Size ``-n auto`` by CPUs and memory, so local runs cannot exhaust either."""
    try:
        return worker_count(
            cpus=os.cpu_count(),
            memory_bytes=physical_memory_bytes(),
            environ=os.environ,
        )
    except ValueError as error:
        raise pytest.UsageError(str(error)) from error


def hold_run_lock(config: pytest.Config) -> None:
    """Queue test controllers before xdist starts workers."""
    if any(config.getoption(name) for name in _QUERY_OPTIONS):
        return
    slot = hold_workload()
    try:
        slot.__enter__()
    except WorkloadError as error:
        raise pytest.UsageError(str(error)) from error
    config.stash[_RUN_LOCK] = slot


def pytest_unconfigure(config: pytest.Config) -> None:
    """Release the run lock held by this process."""
    slot = config.stash.get(_RUN_LOCK, None)
    if slot is not None:
        del config.stash[_RUN_LOCK]
        slot.__exit__(None, None, None)


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    """Mark each test with the suite named by its top-level tests/ directory."""
    root = Path(__file__).parent
    for item in items:
        suite = item.path.relative_to(root).parts[0]
        if suite in _SUITES and item.get_closest_marker(suite) is None:
            item.add_marker(suite)


@pytest.fixture
def source_root(tmp_path: Path) -> Path:
    """Create a complete, isolated Agent Kit source tree."""
    root = tmp_path / "kit"
    root.mkdir()
    catalog = {
        "schema_version": 1,
        "version": "0.1.0",
        "supported_runtimes": ["copilot", "claude"],
        "budgets": {
            "policy_lines": 120,
            "skill_body_lines": 300,
            "description_chars": 350,
            "profile_description_chars": 6500,
        },
        "bundles": {
            "toolkit": {"path": ".", "kind": "project"},
            "shared": {"path": "packages/shared", "kind": "portable"},
            "backend": {"path": "packages/backend", "kind": "portable"},
            "frontend": {"path": "packages/frontend", "kind": "portable"},
            "iac": {"path": "packages/iac", "kind": "portable"},
        },
        "profiles": {
            "toolkit": {"extends": [], "bundles": ["toolkit", "shared"]},
            "shared": {"extends": [], "bundles": ["shared"]},
            "backend": {"extends": ["shared"], "bundles": ["backend"]},
            "frontend": {"extends": ["shared"], "bundles": ["frontend"]},
            "fullstack": {"extends": ["backend", "frontend"], "bundles": []},
            "iac": {"extends": ["shared"], "bundles": ["iac"]},
        },
    }
    (root / "catalog.json").write_text(json.dumps(catalog, indent=2), encoding="utf-8")
    (root / "apm-policy.yml").write_text(
        """name: Agent Kit source and dependency policy
version: "1.0.0"
enforcement: block
fetch_failure: block
dependencies:
  allow: []
mcp:
  allow:
    - azure
    - chrome-devtools
    - context7
    - github
    - langfuse-docs
    - microsoft-learn
    - playwright
    - postman
    - shadcn
    - storybook
    - temporal-docs
    - terraform
  self_defined: allow
  trust_transitive: false
  transport:
    allow:
      - http
      - stdio
manifest:
  required_fields:
    - name
    - version
    - includes
    - license
  require_explicit_includes: true
  scripts: deny
security:
  integrity:
    require_hashes: true
  audit:
    fail_on_drift: true
""",
        encoding="utf-8",
    )
    (root / "AGENTS.md").write_text("# Source policy\n", encoding="utf-8")
    (root / "LICENSE").write_text("MIT License\nSynthetic fixture\n", encoding="utf-8")
    (root / "llms.txt").write_text(
        "# Index\n\n[Policy](apm-policy.yml)\n", encoding="utf-8"
    )

    bundles = {
        "toolkit": (".", "project"),
        "shared": ("packages/shared", "portable"),
        "backend": ("packages/backend", "portable"),
        "frontend": ("packages/frontend", "portable"),
        "iac": ("packages/iac", "portable"),
    }
    for name, (relative, _kind) in bundles.items():
        bundle_root = root / relative
        apm_root = bundle_root / ".apm"
        instruction_dir = apm_root / "instructions"
        skill_dir = apm_root / "skills" / f"kit-{name}"
        instruction_dir.mkdir(parents=True)
        skill_dir.mkdir(parents=True)
        manifest = {
            "name": f"agent-kit-{name}",
            "version": "0.1.0",
            "description": f"{name} source bundle",
            "targets": ["copilot", "claude"],
            "includes": [".apm/instructions/", ".apm/skills/"],
            "dependencies": {},
            "executables": {},
            "license": "MIT",
        }
        (bundle_root / "apm.yml").write_text(
            json.dumps(manifest, indent=2), encoding="utf-8"
        )
        (instruction_dir / f"kit-{name}.instructions.md").write_text(
            "---\n"
            f"description: Instructions for {name}.\n"
            'applyTo: "**/*.py"\n'
            "---\n\n"
            f"Use the {name} guidance.\n",
            encoding="utf-8",
        )
        (skill_dir / "SKILL.md").write_text(
            "---\n"
            f"name: kit-{name}\n"
            f"description: Review {name} changes carefully.\n"
            "---\n\n"
            f"# {name.title()} review\n\n"
            "Check the relevant contract.\n",
            encoding="utf-8",
        )
    return root
