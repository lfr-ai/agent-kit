"""Invoke the toolkit's canonical gates from an explicit repository target."""

import argparse
import ast
from collections.abc import Sequence
from pathlib import Path
import subprocess
import sys
from typing import Final

GATES: Final[tuple[str, ...]] = (
    "source",
    "native",
    "roles",
    "coverage",
    "conventions",
    "suppressions",
    "governance",
    "docs",
    "drift",
)
_REGISTRIES = frozenset({"_CHECKS", "_NETWORK_CHECKS"})


def _registry_keys(node: ast.stmt) -> set[str]:
    """Return the string keys of one top-level gate registry assignment."""
    if isinstance(node, ast.Assign):
        names = {target.id for target in node.targets if isinstance(target, ast.Name)}
    elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
        names = {node.target.id}
    else:
        return set()
    if not names & _REGISTRIES or not isinstance(node.value, ast.Dict):
        return set()
    return {
        key.value
        for key in node.value.keys
        if isinstance(key, ast.Constant) and isinstance(key.value, str)
    }


def registered_gates(verifier: Path) -> frozenset[str]:
    """Return the ``_CHECKS`` and ``_NETWORK_CHECKS`` keys of ``verifier`` unexecuted."""
    tree = ast.parse(verifier.read_text(encoding="utf-8"), filename=str(verifier))
    return frozenset().union(*(_registry_keys(node) for node in tree.body))


def main(argv: Sequence[str] | None = None) -> int:
    """Return 0 after every canonical gate passes, else the first failing status."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path.cwd())
    args = parser.parse_args(argv)
    root = args.root.resolve()
    verifier = root / "scripts/verify.py"
    if not verifier.is_file():
        sys.stderr.write(
            "Target must be the toolkit checkout containing scripts/verify.py.\n"
        )
        return 1
    try:
        registered = registered_gates(verifier)
    except (OSError, SyntaxError, ValueError) as exc:
        sys.stderr.write(f"Cannot read the gate registry in {verifier}: {exc}\n")
        return 1
    if missing := [gate for gate in GATES if gate not in registered]:
        sys.stderr.write(
            f"Gates {missing} are not registered in {verifier}; "
            "update the agent configuration facade.\n"
        )
        return 1
    for gate in GATES:
        result = subprocess.run(  # noqa: S603 - fixed gate commands, explicit target
            [sys.executable, str(verifier), gate], cwd=root, check=False
        )
        if result.returncode:
            return result.returncode
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
