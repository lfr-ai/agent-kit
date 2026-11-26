---
description: Apply typed Python and documentation conventions.
applyTo: "**/*.py,**/*.py.template"
---

# Python conventions

- Concrete types/explicit errors; no production `Any`, casts or quoted forward refs. Use built-in generics and `X | None`.
- Annotate signatures; private `_UPPER` constants unannotated, public `UPPER` use `Final[T]` (no rebinding, not immutability).
- Prefer frozen, keyword-only, slotted dataclass records; `Protocol` for injected collaborators.
- Closed wire sets: `@unique` `StrEnum`, `auto()` for lowercase member-name values; otherwise explicit values.
  Test serialized values.
- Known dict shapes: `TypedDict`; exact predicates: `TypeIs`, otherwise `TypeGuard`; `Annotated` only when framework-consumed.
- `pathlib.Path`, explicit encodings, absolute imports; no import-time I/O/side effects or wildcard imports.
- Raise specific, actionable exceptions; chain causes with `raise ... from error`.
- Optional parameters keyword-only; name numbers except 0, +/-1 by intent/unit; do not repeat callee defaults.
- Public docstrings: Google style/double-backtick literals; load and follow the complete
  [shape/error contract](../skills/kit-python-service/references/docstrings.md).
- Follow `kit-readability` for comment prose and human-readable pragma reasons.
- Uppercase acronyms; `None`/`isinstance` checks at untrusted boundaries; early `None` guards; direct boolean returns.
- Log once at the handling boundary via `logging.getLogger(__name__)`, with lazy `%` and redacted values.
  No `print` diagnostics, mutable defaults, bare `except` or runtime `assert`.
- Decorators require 2+ consumers of cross-cutting behavior, `functools.wraps` and `ParamSpec`.
- Use `kit-python-service` for callable/module/decorator detail; run `check_python.py --docstrings`.
