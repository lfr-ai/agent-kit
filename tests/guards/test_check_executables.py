"""Git-index executable-bit guard."""

from pathlib import Path
import shutil
import subprocess

import pytest
from scripts.checks.executables import executables_without_shebang, main

_HEADS = {"run.sh": b"#!", "data.txt": b"ab", "plain.py": b"im", "a\tb.sh": b"ab"}


@pytest.mark.parametrize(
    ("index", "expected"),
    [
        ("100755 0 0\trun.sh\x00", []),
        ("100755 0 0\tdata.txt\x00", ["data.txt"]),
        ("100644 0 0\tplain.py\x00100755 0 0\tdata.txt\x00", ["data.txt"]),
        ("", []),
        ("100755 0 0\ta\tb.sh\x00", ["a\tb.sh"]),
    ],
)
def test_executables_without_shebang_reads_index_modes(
    index: str, expected: list[str]
) -> None:
    assert (
        executables_without_shebang(index=index, read_head=_HEADS.__getitem__)
        == expected
    )


@pytest.mark.parametrize(
    ("name", "content", "mode", "expected"),
    [
        ("run.sh", "echo bad\n", "+x", 1),
        ("run.sh", "#!/bin/sh\n", "+x", 0),
        ("plain.txt", "text\n", "-x", 0),
        ("\u00f8.sh", "echo bad\n", "+x", 1),
        ("\u0141.txt", "text\n", "-x", 0),
        ("[ab].sh", "#!/bin/sh\n", "+x", 0),
    ],
)
def test_executable_hook_checks_literal_utf8_index_paths(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    name: str,
    content: str,
    mode: str,
    expected: int,
) -> None:
    git = shutil.which("git")
    assert git is not None
    for variable in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR"):
        monkeypatch.delenv(variable, raising=False)
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path.parent))
    monkeypatch.chdir(tmp_path)
    commands = [
        ("init", "-q"),
        ("config", "core.fileMode", "false"),
        ("add", "--", name, "a.sh"),
        ("update-index", f"--chmod={mode}", "--", name),
        ("update-index", "--chmod=+x", "--", "a.sh"),
    ]
    (tmp_path / name).write_text(content, encoding="utf-8")
    (tmp_path / "a.sh").write_text("no shebang\n", encoding="utf-8")
    for args in commands:
        subprocess.run(  # noqa: S603 - isolated fixture git commands, no shell
            [git, "--literal-pathspecs", *args],
            check=True,
            capture_output=True,
            encoding="utf-8",
        )
    assert main([name]) == expected
    output = capsys.readouterr()
    if expected:
        assert output.err.startswith(f"{name}: executable in git without a shebang;")
    else:
        assert output.err == ""
