---
description: Apply typed Python and documentation conventions.
applyTo: "**/*.py,**/*.py.template"
---

# Python conventions

- Concrete types/explicit errors; no production `Any`, casts or quoted forward refs. Use built-in generics and `X | None`.
- Annotate signatures; optional parameters keyword-only; do not repeat callee defaults.
- No magic numbers (Ruff `PLR2004`): name all but 0, +/-1; private `_UPPER` unannotated, public `Final[T]`.
- Frozen, keyword-only, slotted dataclass records; `Protocol` for injected collaborators.
- Closed sets: `@unique` enums; `StrEnum` `auto()` only for lowercase member-name values. Test serialized values.
- Validate once at the boundary (`TypeAdapter`/parser), then trust types: narrow via `isinstance`/`match`/`TypeIs`,
  `assert_never` ends closed dispatch; no checks/casts just for the checker.
- `pathlib.Path`, explicit encodings, absolute imports; no import-time I/O/side effects or wildcard imports.
- Raise specific, actionable exceptions; chain causes with `raise ... from error`.
- Public docstrings: Google style/double-backtick literals; load and follow the complete
  [shape/error contract](../skills/kit-python-service/references/docstrings.md).
- Follow `kit-readability` for comment prose and human-readable pragma reasons.
- Uppercase acronyms; early `None` guards; direct boolean returns.
- Log once at the handling boundary via `logging.getLogger(__name__)`, with lazy `%` and redacted values.
  No `print` diagnostics, mutable defaults, bare `except` or runtime `assert`.
- Decorators require 2+ consumers of cross-cutting behavior, `functools.wraps` and `ParamSpec`.
- Use `kit-python-typing` for narrowing and `kit-python-service` for callable/module/decorator detail;
  run `check_python.py --docstrings`.
