"""Delivery contracts for hook registrations shipped by the shared package."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

from agent_kit.core.executables import BASH_HOOK_LAUNCHER, POWERSHELL_HOOK_LAUNCHER

_HOOKS = Path(__file__).resolve().parents[2] / "packages/shared/.apm/hooks"
_SCRIPTS = _HOOKS / "scripts"
_REGISTRATIONS = sorted(_HOOKS.glob("*.json"))
_COPILOT_DEFAULT_TIMEOUT_SECONDS = 30
# The stand-in shims fail at once, so this only stops a hang; shell start-up on a
# loaded Windows runner can exceed the host budget without any shim running.
_LAUNCHER_HANG_SECONDS = 120
_EXIT_BLOCK = 2
_BASH_LAUNCHER = f"{BASH_HOOK_LAUNCHER}./scripts/"
_POWERSHELL_LAUNCHER = f"{POWERSHELL_HOOK_LAUNCHER}./scripts/"


def _entries(registration: Path) -> list[dict[str, object]]:
    data = json.loads(registration.read_text(encoding="utf-8"))
    return [entry for event in data["hooks"].values() for entry in event]


def test_registrations_exist() -> None:
    assert [path.name for path in _REGISTRATIONS] == ["git-guard.json"]


@pytest.mark.parametrize("registration", _REGISTRATIONS, ids=lambda path: path.name)
def test_registration_uses_the_copilot_schema_version(registration: Path) -> None:
    data = json.loads(registration.read_text(encoding="utf-8"))

    assert data["version"] == 1
    assert set(data["hooks"]) == {"preToolUse"}


@pytest.mark.parametrize("registration", _REGISTRATIONS, ids=lambda path: path.name)
def test_every_entry_names_both_shells(registration: Path) -> None:
    """Windows hosts read ``powershell``; Linux hosts and the cloud agent read ``bash``.

    ``type`` is omitted because Copilot and APM both default it to ``command``.
    """
    for entry in _entries(registration):
        assert "type" not in entry
        assert str(entry["bash"]).startswith(_BASH_LAUNCHER)
        assert str(entry["powershell"]).startswith(_POWERSHELL_LAUNCHER)
        assert (
            Path(str(entry["bash"]).split("/")[-1]).stem
            == Path(str(entry["powershell"]).split("/")[-1]).stem
        )


def _launcher_shells() -> list[tuple[str, str]]:
    found: list[tuple[str, str]] = []
    for name in ("pwsh", "powershell"):
        executable = shutil.which(name)
        if executable is not None:
            found.append(("powershell", executable))
    # On Windows ``bash`` on PATH may be WSL; Claude Code uses Git Bash.
    git_bash = Path(os.environ.get("PROGRAMFILES", "")) / "Git/bin/bash.exe"
    bash = str(git_bash) if os.name == "nt" else shutil.which("bash")
    if bash is not None and Path(bash).is_file():
        found.append(("bash", bash))
    return found


def _broken_interpreters(root: Path) -> list[Path]:
    """Shadow the real interpreter with a slow shim and a Store alias stand-in.

    Each stand-in fails if it ever runs: the ``.exe`` files are not executables and
    the scripts exit 9009 like the Microsoft Store alias.
    """
    directories = [root / "pyenv-win/shims", root / "WindowsApps"]
    for directory in directories:
        directory.mkdir(parents=True)
        for name in ("python", "python3"):
            (directory / f"{name}.exe").write_text("not a program", encoding="utf-8")
            script = directory / name
            script.write_text("#!/bin/sh\nexit 9009\n", encoding="utf-8")
            script.chmod(0o755)
    return directories


@pytest.mark.parametrize(
    ("key", "shell"), _launcher_shells(), ids=lambda value: Path(value).stem
)
@pytest.mark.parametrize(
    ("payload", "expected_status"),
    [
        (json.dumps({"toolName": "view", "toolArgs": {"path": "README.md"}}), 0),
        ("not JSON", _EXIT_BLOCK),
    ],
)
def test_launcher_skips_interpreter_shims_earlier_on_path(
    key: str, shell: str, tmp_path: Path, payload: str, expected_status: int
) -> None:
    """Bare ``python`` may hit a shim beyond the hook timeout or the Store alias,
    and a fail-closed hook that cannot start blocks every tool call.
    """
    (entry,) = _entries(_REGISTRATIONS[0])
    shims = _broken_interpreters(tmp_path)
    path = os.pathsep.join(
        [*map(str, shims), str(Path(sys.executable).parent), os.environ["PATH"]]
    )
    arguments = (
        [shell, *str(entry[key]).split()[1:]]
        if key == "powershell"
        else [shell, "-c", str(entry[key])]
    )

    result = subprocess.run(  # noqa: S603 - fixed shell and the shipped launcher
        arguments,
        input=payload,
        capture_output=True,
        text=True,
        check=False,
        cwd=_HOOKS,
        env={**os.environ, "PATH": path},
        timeout=_LAUNCHER_HANG_SECONDS,
    )

    assert result.returncode == expected_status, result.stderr


@pytest.mark.skipif(shutil.which("pwsh") is None, reason="needs PowerShell 7")
def test_powershell_launcher_blocks_when_only_shims_remain(tmp_path: Path) -> None:
    """Without a usable interpreter the launcher must fail closed."""
    shims = _broken_interpreters(tmp_path)

    result = subprocess.run(  # noqa: S603 - fixed shell and the shipped launcher
        [
            str(shutil.which("pwsh")),
            "-NoProfile",
            "-File",
            str(_SCRIPTS / "git_guard.ps1"),
        ],
        input=json.dumps({"toolName": "view", "toolArgs": {"path": "README.md"}}),
        capture_output=True,
        text=True,
        check=False,
        cwd=_HOOKS,
        env={**os.environ, "PATH": os.pathsep.join(map(str, shims))},
        timeout=_LAUNCHER_HANG_SECONDS,
    )

    assert result.returncode == _EXIT_BLOCK
    assert "blocked" in result.stderr


@pytest.mark.skipif(os.name == "nt", reason="POSIX sh is Git Bash on Windows")
def test_bash_launcher_runs_under_posix_sh() -> None:
    """A host may run the registration with ``/bin/sh`` instead of Bash."""
    (entry,) = _entries(_REGISTRATIONS[0])
    result = subprocess.run(  # noqa: S603 - fixed shell and the shipped launcher
        ["/bin/sh", "-c", str(entry["bash"])],
        input=json.dumps({"toolName": "view", "toolArgs": {"path": "README.md"}}),
        capture_output=True,
        text=True,
        check=False,
        cwd=_HOOKS,
        timeout=_LAUNCHER_HANG_SECONDS,
    )

    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize("registration", _REGISTRATIONS, ids=lambda path: path.name)
def test_timeouts_are_explicit_and_within_the_host_maximum(registration: Path) -> None:
    """Interpreter start-up under on-access scanning can exceed 10 s; a hook that
    times out errors and blocks every tool call, so allow the full host budget.
    """
    for entry in _entries(registration):
        timeout = entry["timeoutSec"]
        assert type(timeout) is int
        assert 1 <= timeout <= _COPILOT_DEFAULT_TIMEOUT_SECONDS


@pytest.mark.parametrize("registration", _REGISTRATIONS, ids=lambda path: path.name)
def test_commands_are_relative_so_the_installer_can_root_them(
    registration: Path,
) -> None:
    """APM rewrites ``./scripts/...`` to the deployed hook directory per host."""
    for entry in _entries(registration):
        for key in ("bash", "powershell"):
            command = str(entry[key])
            assert " ./scripts/" in command
            assert not Path(command.rsplit(maxsplit=1)[-1]).is_absolute()
            assert "cwd" not in entry
            assert ".." not in command


@pytest.mark.parametrize("registration", _REGISTRATIONS, ids=lambda path: path.name)
def test_registered_scripts_and_their_policy_ship_together(registration: Path) -> None:
    for entry in _entries(registration):
        for key in ("bash", "powershell"):
            script = _SCRIPTS / str(entry[key]).rsplit("/", 1)[-1]
            assert script.is_file()
            assert (_SCRIPTS / f"{script.stem}.py").is_file()
    assert (_SCRIPTS / "git-guard.policy").is_file()


def test_policy_enforces_and_fails_closed() -> None:
    """The engine defaults are enforce, fail-closed and 2 MiB, so none is restated."""
    policy = json.loads((_SCRIPTS / "git-guard.policy").read_text(encoding="utf-8"))

    assert {"mode", "fail_mode", "max_input_bytes"}.isdisjoint(policy)


def _run_launcher(directory: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(  # noqa: S603 - fixed interpreter and copied script
        [sys.executable, str(directory / "git_guard.py")],
        input="{}",
        capture_output=True,
        text=True,
        check=False,
        env={"PATH": ""},
    )


def test_launcher_blocks_when_the_engine_is_missing(tmp_path: Path) -> None:
    """A traceback exits 1, which Claude Code treats as a non-blocking error."""
    shutil.copy(_SCRIPTS / "git_guard.py", tmp_path / "git_guard.py")

    result = _run_launcher(tmp_path)

    assert result.returncode == _EXIT_BLOCK
    assert "blocked" in result.stderr
    assert result.stdout == ""


def test_launcher_blocks_when_the_engine_is_broken(tmp_path: Path) -> None:
    shutil.copy(_SCRIPTS / "git_guard.py", tmp_path / "git_guard.py")
    (tmp_path / "tool_guard.py").write_text("def broken(:\n", encoding="utf-8")

    result = _run_launcher(tmp_path)

    assert result.returncode == _EXIT_BLOCK
    assert "blocked" in result.stderr


def test_launcher_blocks_when_the_engine_cannot_import(tmp_path: Path) -> None:
    """Python 3.10 lacks ``datetime.UTC``; an ImportError must not fail open."""
    shutil.copy(_SCRIPTS / "git_guard.py", tmp_path / "git_guard.py")
    (tmp_path / "tool_guard.py").write_text(
        "import agent_kit_missing_module\n", encoding="utf-8"
    )

    result = _run_launcher(tmp_path)

    assert result.returncode == _EXIT_BLOCK
    assert "blocked" in result.stderr
    assert result.stdout == ""


@pytest.mark.parametrize("registration", _REGISTRATIONS, ids=lambda path: path.name)
def test_claude_blocks_the_action_when_a_hook_cannot_run(registration: Path) -> None:
    """Covers failures the launcher cannot report, such as a missing interpreter."""
    for entry in _entries(registration):
        assert entry["onFailure"] == "block"
