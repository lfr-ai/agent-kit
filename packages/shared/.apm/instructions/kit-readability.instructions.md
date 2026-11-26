---
description: Apply comment and code readability rules.
applyTo: "**/*.py,**/*.ts,**/*.tsx,**/*.js,**/*.jsx,**/*.toml,**/*.yaml,**/*.yml,**/*.ini,**/*.cfg,**/*.jsonc,**/*.tf,**/*.hcl,**/*.bicep,**/.coveragerc,**/.editorconfig,**/.importlinter,**/Dockerfile,**/Containerfile,**/*.template,**/*.template.*,**/*.j2,**/*.jinja,**/*.jinja2"
---

# Readability

- Comment non-obvious intent, not evident behavior; write comment sentences capitalized and punctuated, while short
  inline fragments may stay fragments. `kit-refactor` holds the complete comment contract.
- Keep identifiers and tool directives in comments intact; judge prose and format exceptions in context, not by
  per-line heuristics.

These rules apply to code, including code inside templates, not to configuration values or template prose:

- Name files and symbols by domain responsibility, not one class per file; keep one abstraction level per function and
  extract a named helper for any block that needs a what-it-does comment.
- Prefer guards over nesting beyond about three levels; name condition parts at three or more operands.
- Keep parameter lists short; group related values in typed records and replace boolean flags with functions or enums.
- Replace magic numbers and strings with constants named for intent and unit; keep data flow explicit, with no hidden
  argument mutation, module state or distant effects.
- Prefer plain flow over clever one-liners, nested comprehensions or chained conditionals.
- Keep related code close; shared knowledge has one semantic owner, never a constants dump. Add folders or wrappers
  only for demonstrated cohesion, reuse or boundaries.
- Keep functions and modules small enough for one review pass; split by responsibility, not line count.
- Use `kit-refactor` to reduce complexity and run the naming, type, docstring, complexity and architecture gates.
