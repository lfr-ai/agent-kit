# /// script
# requires-python = ">=3.13"
# dependencies = []
# ///
"""Flag Django settings and request-path mistakes in source, without importing it.

Rules (select with ``--rule``, repeatable; default: all):

- ``debug-true``: ``DEBUG = True`` as a literal in a settings module (a file
  named ``settings.py`` or any module inside a ``settings`` package). Derive
  ``DEBUG`` from the typed stage instead.
- ``secret-literal``: ``SECRET_KEY`` assigned a string literal in any module.
- ``allowed-hosts-wildcard``: an ``ALLOWED_HOSTS`` literal list, tuple, or set
  containing ``"*"``.
- ``environ-outside-settings``: an environment read (``os.environ[...]``,
  ``os.environ.get``, ``os.getenv``, or any other use of ``os.environ``)
  outside the ``settings`` and ``environment`` modules (and modules inside a
  ``settings`` package). Writes are allowed anywhere: item assignment or
  deletion and ``setdefault``, ``update``, or ``clear`` calls, such as
  ``DJANGO_SETTINGS_MODULE`` in ``manage.py`` or SDK opt-outs set before an
  import. Matched only when the name is bound by an import of ``os``.
- ``raw-sql-format``: ``execute``, ``executemany``, or ``raw`` called with SQL
  built by an f-string, ``%`` formatting, ``str.format``, or concatenation
  with a non-literal. Pass parameters separately.
- ``blocking-in-async``: ``time.sleep``, ``requests``, synchronous ``httpx``
  helpers, ``urllib.request.urlopen``, or ``subprocess`` calls directly inside
  an ``async def``, matched only when the call's first name is bound by an
  import.

Module classification uses the scanned path relative to each argument, so a
``settings`` folder above the scanned root does not change the result.
Limitations: values computed at runtime, settings split across dynamically
imported modules, and ORM calls made from async code are not analyzed.

Output: one ``path:line: [rule] message`` line per finding on stdout, sorted.
Exit codes: 0 no findings, 1 findings, 2 usage error or unreadable input.
Run ``--self-test`` for built-in regressions.
"""

import argparse
import ast
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
import sys
from typing import Final

_EXIT_FINDINGS = 1
_EXIT_INPUT_ERROR = 2
_EXCLUDED = frozenset({".venv", "venv", "node_modules", "build", "dist", "__pycache__"})
RULES: Final[tuple[str, ...]] = (
    "debug-true",
    "secret-literal",
    "allowed-hosts-wildcard",
    "environ-outside-settings",
    "raw-sql-format",
    "blocking-in-async",
)
_SETTINGS = "settings"
_ENVIRONMENT_MODULES = frozenset({_SETTINGS, "environment"})
_ENVIRONMENT_NAMES = frozenset({"os.environ", "os.environb", "os.getenv"})
_ENVIRONMENT_WRITE_METHODS = frozenset({"setdefault", "update", "clear"})
_SQL_METHODS = frozenset({"execute", "executemany", "raw"})
_BLOCKING_EXACT = frozenset(
    {
        "time.sleep",
        "urllib.request.urlopen",
        "subprocess.run",
        "subprocess.call",
        "subprocess.check_call",
        "subprocess.check_output",
        "httpx.get",
        "httpx.post",
        "httpx.put",
        "httpx.patch",
        "httpx.delete",
        "httpx.request",
        "httpx.Client",
    }
)
_BLOCKING_MODULES = ("requests.",)


@dataclass(frozen=True, kw_only=True, slots=True)
class Finding:
    """One rule violation.

    Attributes:
        path: Display path of the source file.
        line: One-based line number.
        rule: Rule identifier.
        message: Actionable description.
    """

    path: str
    line: int
    rule: str
    message: str

    def render(self) -> str:
        """Return the ``path:line: [rule] message`` form."""
        return f"{self.path}:{self.line}: [{self.rule}] {self.message}"


def analyze_source(
    text: str, path: str, *, module_path: str | None = None
) -> list[Finding]:
    """Return every finding in one module.

    Args:
        text (str): Python source text; unparsable text raises ``SyntaxError``.
        path (str): Display path used in findings.
        module_path (str | None): POSIX path used to classify the module;
            defaults to ``path``.

    Returns:
        Findings for all rules, unsorted.
    """
    tree = ast.parse(text, filename=path)
    aliases = _import_aliases(tree)
    module = PurePosixPath(module_path or path)
    in_settings_package = _SETTINGS in module.parent.parts
    settings_module = in_settings_package or module.stem == _SETTINGS
    findings = [
        *_assignment_findings(tree, path, settings_module=settings_module),
        *_raw_sql_findings(tree, path),
        *_blocking_findings(tree, path, aliases),
    ]
    if not (in_settings_package or module.stem in _ENVIRONMENT_MODULES):
        findings.extend(_environ_findings(tree, path, aliases))
    return findings


def check_sources(
    sources: Iterable[tuple[str, str]],
    *,
    rules: frozenset[str] = frozenset(RULES),
    module_paths: dict[str, str] | None = None,
) -> list[str]:
    """Check modules and render the selected findings.

    Args:
        sources (Iterable[tuple[str, str]]): ``(display path, source text)`` pairs;
            unparsable text raises ``SyntaxError``.
        rules (frozenset[str]): Enabled rule identifiers.
        module_paths (dict[str, str] | None): Optional display path to
            classification path mapping; display paths are used when absent.

    Returns:
        Rendered findings sorted by path, line, and rule.
    """
    classification = module_paths or {}
    findings = [
        finding
        for path, text in sources
        for finding in analyze_source(text, path, module_path=classification.get(path))
        if finding.rule in rules
    ]
    return [
        finding.render()
        for finding in sorted(
            findings, key=lambda item: (item.path, item.line, item.rule)
        )
    ]


def _import_aliases(tree: ast.Module) -> dict[str, str]:
    """Map local names to their dotted imports, e.g. ``getenv`` to ``os.getenv``."""
    aliases: dict[str, str] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                local = alias.asname or alias.name.split(".")[0]
                aliases[local] = alias.name if alias.asname else local
        elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
            aliases.update(
                {
                    alias.asname or alias.name: f"{node.module}.{alias.name}"
                    for alias in node.names
                    if alias.name != "*"
                }
            )
    return aliases


def _imported_dotted(node: ast.expr, aliases: dict[str, str]) -> str | None:
    """Return the import-resolved dotted name when its first name is imported."""
    parts: list[str] = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    if not isinstance(node, ast.Name) or node.id not in aliases:
        return None
    parts.append(aliases[node.id])
    return ".".join(reversed(parts))


def _assigned(node: ast.stmt) -> list[tuple[str, ast.expr]]:
    """Return ``(name, value)`` pairs for simple assignments to plain names."""
    if isinstance(node, ast.Assign):
        return [
            (target.id, node.value)
            for target in node.targets
            if isinstance(target, ast.Name)
        ]
    if (
        isinstance(node, ast.AnnAssign)
        and isinstance(node.target, ast.Name)
        and node.value is not None
    ):
        return [(node.target.id, node.value)]
    return []


def _assignment_findings(
    tree: ast.Module, path: str, *, settings_module: bool
) -> list[Finding]:
    """Report literal ``DEBUG``, ``SECRET_KEY``, and ``ALLOWED_HOSTS`` values.

    Args:
        tree (ast.Module): Parsed module.
        path (str): Display path used in findings.
        settings_module (bool): Whether ``debug-true`` applies to this module.

    Returns:
        Findings for the three assignment rules.
    """
    findings: list[Finding] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.stmt):
            continue
        for name, value in _assigned(node):
            violation = _assignment_rule(name, value, settings_module=settings_module)
            if violation:
                rule, message = violation
                findings.append(
                    Finding(path=path, line=node.lineno, rule=rule, message=message)
                )
    return findings


def _assignment_rule(
    name: str, value: ast.expr, *, settings_module: bool
) -> tuple[str, str] | None:
    """Return the ``(rule, message)`` an assignment violates, if any.

    Args:
        name (str): Assigned name.
        value (ast.expr): Assigned expression.
        settings_module (bool): Whether ``debug-true`` applies.

    Returns:
        The violated rule and its message, or ``None`` when the assignment is safe.
    """
    literal = value.value if isinstance(value, ast.Constant) else None
    if name == "DEBUG" and settings_module and literal is True:
        return "debug-true", "DEBUG is a literal True; derive it from the typed stage"
    if name == "SECRET_KEY" and isinstance(literal, str):
        return (
            "secret-literal",
            "SECRET_KEY is a string literal; read it from environment-backed settings",
        )
    if name == "ALLOWED_HOSTS" and _has_wildcard(value):
        return (
            "allowed-hosts-wildcard",
            "ALLOWED_HOSTS contains '*'; list the served host names",
        )
    return None


def _has_wildcard(node: ast.expr) -> bool:
    """Return whether a literal sequence contains ``"*"``."""
    return isinstance(node, ast.List | ast.Tuple | ast.Set) and any(
        isinstance(item, ast.Constant) and item.value == "*" for item in node.elts
    )


def _environ_findings(
    tree: ast.Module, path: str, aliases: dict[str, str]
) -> list[Finding]:
    """Report environment reads outside the settings boundary modules."""
    parents = {
        child: node for node in ast.walk(tree) for child in ast.iter_child_nodes(node)
    }
    findings: list[Finding] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Attribute | ast.Name):
            continue
        name = _imported_dotted(node, aliases)
        if name in _ENVIRONMENT_NAMES and not _is_environ_write(
            node, parents.get(node)
        ):
            findings.append(
                Finding(
                    path=path,
                    line=node.lineno,
                    rule="environ-outside-settings",
                    message=(
                        f"'{name}' read outside settings; read typed values from "
                        "django.conf.settings"
                    ),
                )
            )
    return findings


def _is_environ_write(node: ast.Attribute | ast.Name, parent: ast.AST | None) -> bool:
    """Return whether an environment reference only stores or deletes values.

    Args:
        node (ast.Attribute | ast.Name): Reference that resolves to the environment.
        parent (ast.AST | None): Enclosing node, or ``None`` at module level.

    Returns:
        True for item assignment or deletion, augmented assignment, and
        ``setdefault``, ``update``, or ``clear`` on the mapping.
    """
    if isinstance(node.ctx, ast.Store | ast.Del):
        return True
    if isinstance(parent, ast.Subscript) and parent.value is node:
        return isinstance(parent.ctx, ast.Store | ast.Del)
    return (
        isinstance(parent, ast.Attribute)
        and parent.value is node
        and parent.attr in _ENVIRONMENT_WRITE_METHODS
    )


def _raw_sql_findings(tree: ast.Module, path: str) -> list[Finding]:
    """Report SQL passed to ``execute`` or ``raw`` after string formatting."""
    return [
        Finding(
            path=path,
            line=node.lineno,
            rule="raw-sql-format",
            message=(
                f"SQL passed to '{node.func.attr}' is built by string formatting; "
                "pass parameters separately"
            ),
        )
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr in _SQL_METHODS
        and node.args
        and _is_formatted(node.args[0])
    ]


def _is_formatted(node: ast.expr) -> bool:
    """Return whether an expression builds a string from non-literal parts."""
    if isinstance(node, ast.JoinedStr):
        return any(isinstance(part, ast.FormattedValue) for part in node.values)
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Mod):
        return isinstance(node.left, ast.Constant) and isinstance(node.left.value, str)
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        return not (_is_literal(node.left) and _is_literal(node.right))
    return (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == "format"
        and isinstance(node.func.value, ast.Constant)
    )


def _is_literal(node: ast.expr) -> bool:
    """Return whether an expression is a string literal or literal concatenation."""
    if isinstance(node, ast.Constant):
        return isinstance(node.value, str)
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        return _is_literal(node.left) and _is_literal(node.right)
    return False


def _blocking_findings(
    tree: ast.Module, path: str, aliases: dict[str, str]
) -> list[Finding]:
    """Report blocking calls made directly inside ``async def`` bodies."""
    findings: list[Finding] = []
    for function in ast.walk(tree):
        if not isinstance(function, ast.AsyncFunctionDef):
            continue
        for call in _direct_calls(function):
            name = _imported_dotted(call.func, aliases)
            if name and (name in _BLOCKING_EXACT or name.startswith(_BLOCKING_MODULES)):
                findings.append(
                    Finding(
                        path=path,
                        line=call.lineno,
                        rule="blocking-in-async",
                        message=(
                            f"blocking call '{name}' in async def '{function.name}'; "
                            "use an async client, a sync view, or sync_to_async"
                        ),
                    )
                )
    return findings


def _direct_calls(function: ast.AsyncFunctionDef) -> list[ast.Call]:
    """Return calls in a function body, skipping nested function scopes."""
    calls: list[ast.Call] = []
    pending: list[ast.AST] = list(function.body)
    while pending:
        node = pending.pop()
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef | ast.Lambda):
            continue
        if isinstance(node, ast.Call):
            calls.append(node)
        pending.extend(ast.iter_child_nodes(node))
    return calls


def collect(
    paths: Sequence[Path], *, excluded: frozenset[str]
) -> list[tuple[Path, str]]:
    """Expand files and directories into Python files with classification paths.

    Args:
        paths (Sequence[Path]): Files or directories.
        excluded (frozenset[str]): Directory names to skip.

    Returns:
        Sorted ``(file, POSIX path relative to its argument)`` pairs; a file
        argument keeps its own name.

    Raises:
        FileNotFoundError: A path does not exist.
    """
    files: dict[Path, str] = {}
    for path in paths:
        if not path.exists():
            msg = f"path does not exist: {path}"
            raise FileNotFoundError(msg)
        if path.is_file():
            files[path] = path.name
            continue
        for candidate in path.rglob("*.py"):
            relative = candidate.relative_to(path)
            if not excluded.intersection(relative.parts):
                files[candidate] = relative.as_posix()
    return sorted(files.items())


def self_test() -> list[str]:
    """Return rules that missed a violation or reported clean sources."""
    cases = (
        ("app/settings.py", "DEBUG = True\n", "debug-true"),
        ("app/settings/local.py", "DEBUG: bool = True\n", "debug-true"),
        ("app/settings.py", "SECRET_KEY = 'django-insecure-x'\n", "secret-literal"),
        ("app/settings.py", "ALLOWED_HOSTS = ['*']\n", "allowed-hosts-wildcard"),
        (
            "app/views.py",
            "import os\nTOKEN = os.environ['TOKEN']\n",
            "environ-outside-settings",
        ),
        (
            "app/views.py",
            "from os import getenv\nTOKEN = getenv('TOKEN')\n",
            "environ-outside-settings",
        ),
        (
            "app/wsgi.py",
            "import os\nos.environ['A'] = 'b'\nTOKEN = os.environ.get('TOKEN')\n",
            "environ-outside-settings",
        ),
        (
            "app/views.py",
            "def f(cursor, pk):\n    cursor.execute(f'SELECT {pk}')\n",
            "raw-sql-format",
        ),
        (
            "app/views.py",
            "def f(cursor, pk):\n    cursor.execute('SELECT %s' % pk)\n",
            "raw-sql-format",
        ),
        (
            "app/views.py",
            "def f(Item, pk):\n    Item.objects.raw('SELECT ' + pk)\n",
            "raw-sql-format",
        ),
        (
            "app/views.py",
            "import time\nasync def view(request):\n    time.sleep(1)\n",
            "blocking-in-async",
        ),
        (
            "app/views.py",
            "import requests\nasync def view(request):\n    requests.get('u')\n",
            "blocking-in-async",
        ),
    )
    failures: list[str] = []
    for path, source, rule in cases:
        found = check_sources([(path, source)])
        if not any(f"[{rule}]" in item for item in found):
            failures.append(f"self-test missed {rule}: {found}")
    clean = [
        (
            "app/settings.py",
            (
                "import os\nfrom app.environment import load\nenv = load()\n"
                "DEBUG = env.stage == 'local'\nSECRET_KEY = env.secret_key\n"
                "ALLOWED_HOSTS = ['api.example.test']\n"
                "os.environ.setdefault('X', '1')\n"
            ),
        ),
        (
            "manage.py",
            "import os\nos.environ.setdefault('DJANGO_SETTINGS_MODULE', 'a')\n",
        ),
        (
            "app/telemetry.py",
            (
                "import os\nfrom os import environ\nos.environ['A'] = 'true'\n"
                "environ['B'] = 'true'\ndel os.environ['A']\nos.environ.update(C='1')\n"
            ),
        ),
        ("app/views.py", "DEBUG = True\n"),
        (
            "app/health.py",
            (
                "import asyncio\n"
                "def ready(cursor, pk):\n"
                "    cursor.execute('SELECT 1 WHERE id = %s', [pk])\n"
                "    cursor.execute('SELECT ' + '1')\n"
                "async def view(request, repo):\n    await asyncio.sleep(1)\n"
                "    requests = await repo.pending()\n    requests.append(1)\n"
                "    def worker():\n        time.sleep(1)\n"
                "environ = {}\nenviron.get('x')\n"
            ),
        ),
    ]
    found = check_sources(clean)
    if found:
        failures.append(f"self-test reported clean sources: {found}")
    return failures


def main(argv: Sequence[str] | None = None) -> int:
    """Run the checker.

    Returns 0 without findings, 1 with findings, 2 for usage or input errors.
    """
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("paths", nargs="*", type=Path, help="files or directories")
    parser.add_argument("--rule", action="append", choices=RULES, default=[])
    parser.add_argument("--exclude", action="append", default=[])
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args(argv)
    if args.self_test:
        failures = self_test()
        sys.stderr.writelines(f"{failure}\n" for failure in failures)
        verdict = "failed" if failures else "passed"
        sys.stdout.write(f"check_django_settings self-test {verdict}.\n")
        return int(bool(failures))
    if not args.paths:
        parser.error("at least one path is required unless --self-test is used")
    try:
        files = collect(args.paths, excluded=_EXCLUDED | set(args.exclude))
        sources = [
            (path.as_posix(), path.read_text(encoding="utf-8")) for path, _ in files
        ]
        module_paths = {path.as_posix(): relative for path, relative in files}
        findings = check_sources(
            sources, rules=frozenset(args.rule or RULES), module_paths=module_paths
        )
    except (OSError, UnicodeError, SyntaxError) as error:
        sys.stderr.write(f"input error: {error}\n")
        return _EXIT_INPUT_ERROR
    for finding in findings:
        sys.stdout.write(f"{finding}\n")
    return _EXIT_FINDINGS if findings else 0


if __name__ == "__main__":
    raise SystemExit(main())
