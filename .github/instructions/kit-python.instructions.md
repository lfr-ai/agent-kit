---
description: Apply the toolkit Python contract.
applyTo: "src/**/*.py,tests/**/*.py,packages/**/*.py,scripts/**/*.py,**/*.py.template"
---

# Toolkit Python contract

- Inject I/O; test selection/validation without files or processes.
- Concrete types; no casts, production `Any` or quoted forward refs. Keyword-only dataclasses; frozen/slotted records.
- Numbers except 0 and +/-1: `UPPER_CASE`; private `_UPPER` unannotated, public `Final[T]`.
- Closed enums: `@unique`; `StrEnum` uses `auto()` only for lowercase member-name values.
- Uppercase acronyms; role-named folders, responsibility-named modules; shared knowledge has one semantic owner.
- Name 3+-operand condition parts; guard `None` early. Meet Ruff limits with helpers, not suppressions.
- Docstrings: double-backtick literals; load and follow `kit-python-service/references/docstrings.md`
  for the complete shape/error rules enforced by conventions.
- Follow `kit-readability` for comment prose and human-readable pragma reasons.
- Catch specific failures; log once at the owning boundary with stdlib `logging`; diagnostics actionable and credential-free.
- Use temporary test workspaces, never personal config or real cloud data; consumers need no toolkit.
