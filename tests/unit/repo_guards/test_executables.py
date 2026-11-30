"""Git-index executable-bit guard."""

import pytest
from scripts.checks.executables import executables_without_shebang

_HEADS = {"run.sh": b"#!", "data.txt": b"ab", "plain.py": b"im"}


@pytest.mark.parametrize(
    ("index", "expected"),
    [
        ("100755 0 0\trun.sh\x00", []),
        ("100755 0 0\tdata.txt\x00", ["data.txt"]),
        ("100644 0 0\tplain.py\x00100755 0 0\tdata.txt\x00", ["data.txt"]),
        ("", []),
    ],
)
def test_executables_without_shebang_reads_index_modes(
    index: str, expected: list[str]
) -> None:
    assert (
        executables_without_shebang(index=index, read_head=_HEADS.__getitem__)
        == expected
    )
