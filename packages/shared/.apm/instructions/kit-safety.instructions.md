---
description: Apply to implementation work across project types.
applyTo: "**"
---

# Implementation safety

- Read ownership, generated markers and nearby conventions. Edit only needed files; regenerate output from source.
- Prefer simple, readable solutions; preserve behavior and safeguards.
- Workers escalate questions. Without real input, report the blocked decision and pause dependent work; auto-replies
  are not consent. Parallelize independent subagents unasked; workers never delegate.
- Use the declared manager, lockfile and toolchain; preserve unrelated changes; do not format untouched files.
- Change tooling, dependency files, CI, hooks, agent/editor settings or metadata only with explicit user
  authorization, including generated changes; general implementation, cleanup or modernization is not consent;
  ask or defer. Honor stricter native denials.
- Preserve correct existing comments; change them only when requested or a related change makes them inaccurate.
- Add a dependency only when the standard library or an existing one cannot; state why.
- Never install or run packages ad hoc (`pip install`, `npx`, `uvx`); change the manifest and lockfile, audit the
  lock, then install locked. Pin tools, hooks, actions and images to exact versions, commits or digests.
- Keep dependencies inward and boundary errors explicit; never swallow failures or fall back silently; chain the cause.
- Keep file operations in the workspace or owned output; resolve and contain user-supplied paths.
- Keep secrets/private/proprietary data out of code, logs, fixtures and transcripts. Never read credential stores,
  acquire cloud identities or call production services while authoring.
- Never weaken assertions, lint rules, type checks or policy gates to pass; fix the cause or report the gap.
- Use focused checks while iterating, the owning gate before handoff.
- Publication, deployment, destructive actions and global setup changes need an explicit operator workflow.
- Report exact checks; distinguish inspection from validation. Start stopped local services (`docker desktop start`)
  and rerun, not report them down; never skip hooks.
