"""Check effective complexity limits with the installed Ruff, not TOML alone."""

import json
from pathlib import Path
import re
import shutil
import subprocess
import sys

import pytest

_ROOT = Path(__file__).resolve().parents[2]
_RUFF = shutil.which("ruff", path=str(Path(sys.executable).parent))
_TIMEOUT_SECONDS = 30
_SETTING = {
    "C901": "mccabe.max_complexity",
    "PLR0912": "pylint.max_branches",
    "PLR0915": "pylint.max_statements",
    "PLR0913": "pylint.max_args",
}
_DEFAULTS = {"C901": 10, "PLR0912": 12, "PLR0915": 50, "PLR0913": 5}
_POLICIES = {
    "root": (
        _ROOT / "ruff.toml",
        {"C901": 6, "PLR0912": 8, "PLR0915": 40, "PLR0913": 8},
    ),
    "starter": (
        _ROOT
        / "packages/starter/template/{% if service == 'api' %}ruff.toml{% endif %}",
        _DEFAULTS,
    ),
    "audit": (
        _ROOT
        / "packages/workflows/.apm/skills/kit-codebase-audit/assets/ruff-audit.toml.template",
        {**_DEFAULTS, "PLR0913": 6},
    ),
}


def _ruff(
    arguments: list[str], *, source: str = ""
) -> subprocess.CompletedProcess[str]:
    assert _RUFF is not None, "Ruff must be installed in the test environment"
    files = (
        [str(_ROOT / "src/agent_kit/__init__.py")]
        if "--show-settings" in arguments
        else ["--stdin-filename", "policy_probe.py", "-"]
    )
    return subprocess.run(  # noqa: S603 - installed Ruff, fixed options and synthetic input
        [
            _RUFF,
            "check",
            "--no-cache",
            *arguments,
            *files,
        ],
        input=source,
        cwd=_ROOT,
        capture_output=True,
        text=True,
        check=False,
        timeout=_TIMEOUT_SECONDS,
    )


def _assert_limits(settings: str, limits: dict[str, int]) -> None:
    for rule, limit in limits.items():
        assert f"linter.{_SETTING[rule]} = {limit}\n" in settings


def _function(*, rule: str, limit: int, name: str) -> str:
    if rule == "PLR0913":
        arguments = ", ".join(f"arg{index}" for index in range(limit))
        return f"def {name}({arguments}):\n    pass\n"
    if rule == "PLR0915":
        body = "    value = 0\n" * limit
    else:
        branches = limit - 1 if rule == "C901" else limit
        body = "    if value:\n        pass\n" * branches
    return f"def {name}(value):\n{body}"


def _probes(limits: dict[str, int]) -> tuple[str, dict[str, tuple[int, int]]]:
    source = ""
    locations: dict[str, tuple[int, int]] = {}
    for rule, limit in limits.items():
        boundary = source.count("\n") + 1
        source += _function(rule=rule, limit=limit, name=f"boundary_{rule.lower()}")
        over = source.count("\n") + 1
        source += _function(rule=rule, limit=limit + 1, name=f"over_{rule.lower()}")
        locations[rule] = (boundary, over)
    return source, locations


def test_native_defaults_used_by_portable_configs() -> None:
    result = _ruff(["--isolated", "--show-settings"])
    assert result.returncode == 0, result.stderr
    _assert_limits(result.stdout, _DEFAULTS)
    assert "linter.flake8_bandit.check_typed_exception = false\n" in result.stdout


@pytest.mark.parametrize("policy", _POLICIES)
def test_complexity_rules_enforce_effective_thresholds(
    policy: str, tmp_path: Path
) -> None:
    template, limits = _POLICIES[policy]
    config = tmp_path / "ruff.toml"
    config.write_text(template.read_text(encoding="utf-8"), encoding="utf-8")
    arguments = ["--config", str(config)]
    settings = _ruff([*arguments, "--show-settings"])
    assert settings.returncode == 0, settings.stderr
    _assert_limits(settings.stdout, limits)
    enabled = settings.stdout.split("linter.rules.enabled = [", 1)[1].split("]", 1)[0]
    assert set(limits) <= set(re.findall(r"\(([A-Z]+\d+)\)", enabled))

    # One process checks both sides of every boundary; unrelated rules stay out.
    source, locations = _probes(limits)
    arguments += ["--select", ",".join(limits), "--output-format", "json"]
    result = _ruff(arguments, source=source)
    assert result.returncode == 1, result.stderr
    diagnostics = json.loads(result.stdout)
    found = {(item["code"], item["location"]["row"]) for item in diagnostics}
    for rule, (boundary, over) in locations.items():
        assert (rule, boundary) not in found, diagnostics
        assert (rule, over) in found, diagnostics

    if policy == "audit":
        report = _ruff([*arguments, "--exit-zero"], source=source)
        assert report.returncode == 0, report.stderr
        assert json.loads(report.stdout) == diagnostics
