"""Check scanner defaults against the repository's installed jscpd."""

import json
from pathlib import Path
import shutil
import subprocess

import pytest

_ROOT = Path(__file__).resolve().parents[2]
_TEMPLATE = (
    "packages/workflows/.apm/skills/kit-duplication-review/assets/jscpd.json.template"
)
_TIMEOUT = 30


@pytest.fixture
def jscpd() -> tuple[str, str]:
    node = shutil.which("node")
    launcher = _ROOT / "node_modules/jscpd/run-jscpd.js"
    if node is None or not launcher.is_file():
        pytest.skip("Node and the locked jscpd installation are required.")
    return node, str(launcher)


def _settings(jscpd: tuple[str, str], configuration: Path) -> dict[str, object]:
    result = subprocess.run(  # noqa: S603 - locked local tool, synthetic configuration
        [*jscpd, "--debug", "--config", str(configuration)],
        cwd=configuration.parent,
        capture_output=True,
        text=True,
        check=True,
        timeout=_TIMEOUT,
    )
    settings = json.loads(result.stdout)
    assert isinstance(settings, dict)
    return settings


@pytest.mark.parametrize("relative", [".jscpd.json", _TEMPLATE])
def test_native_gitignore_default_preserves_effective_configuration(
    relative: str, tmp_path: Path, jscpd: tuple[str, str]
) -> None:
    configuration = json.loads((_ROOT / relative).read_text(encoding="utf-8"))
    assert "gitignore" not in configuration
    target = tmp_path / ".jscpd.json"
    target.write_text(json.dumps(configuration), encoding="utf-8")
    implicit = _settings(jscpd, target)
    target.write_text(
        json.dumps({**configuration, "gitignore": True}), encoding="utf-8"
    )
    explicit = _settings(jscpd, target)
    assert implicit == explicit
    assert implicit["no_gitignore"] is False
    target.write_text(
        json.dumps({**configuration, "noGitignore": True}), encoding="utf-8"
    )
    assert _settings(jscpd, target)["no_gitignore"] is True


@pytest.mark.parametrize(
    ("relative", "expected_exit"), [(".jscpd.json", 0), (_TEMPLATE, 1)]
)
def test_native_duplication_keeps_report_and_threshold_modes_distinct(
    relative: str, expected_exit: int, tmp_path: Path, jscpd: tuple[str, str]
) -> None:
    target = tmp_path / ".jscpd.json"
    configuration = json.loads((_ROOT / relative).read_text(encoding="utf-8"))
    target.write_text(json.dumps(configuration), encoding="utf-8")
    source = tmp_path / "src"
    source.mkdir()
    body = "\n".join(
        f"    total += values[{index}] * {index + 1}" for index in range(12)
    )
    code = f"def calculate(values):\n    total = 0\n{body}\n    return total\n"
    for name in ("first.py", "second.py"):
        (source / name).write_text(code, encoding="utf-8")
    result = subprocess.run(  # noqa: S603 - locked local scanner, synthetic source only
        [*jscpd, "--config", str(target), "--reporters", "json", "src"],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=False,
        timeout=_TIMEOUT,
    )
    assert result.returncode == expected_exit, result.stdout + result.stderr
    report = json.loads(
        (tmp_path / "report/jscpd-report.json").read_text(encoding="utf-8")
    )
    assert report["duplicates"]
    assert report["statistics"]["total"]["percentage"] > 3
