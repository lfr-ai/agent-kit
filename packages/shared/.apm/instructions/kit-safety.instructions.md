---
description: Apply to implementation work across project types.
applyTo: "**"
---

# Implementation safety

- Read package ownership, generated markers and nearby conventions; edit only needed files, and generated files only
  through their source and generator.
- Prefer simple, readable, maintainable solutions with low cognitive load, without removing behavior or safeguards.
- Use the declared manager, lockfile, and toolchain; preserve unrelated changes and do not format untouched files.
- Change tooling, dependency files, CI, hooks, agent/editor settings or metadata only with explicit user
  authorization, including generated changes; general implementation, cleanup or modernization is not consent. Obtain
  approval or defer; honor stricter native denials.
- Preserve correct existing comments; change them only when requested or a related change makes them inaccurate.
- Add dependencies only when the standard library or an existing dependency cannot do the job; state why.
- Never install or run packages ad hoc (`pip install`, `npx`, `uvx`); change the manifest and lockfile, audit the
  lock, then install with the locked command. Pin tools, hooks, actions and images to exact versions, commits or
  digests.
- Keep dependencies inward and boundary errors explicit; never swallow failures or fall back silently; chain the cause.
- Keep file operations within the workspace or owned output; resolve and contain user-supplied paths.
- Do not disclose secrets, private data or proprietary content in code, logs, fixtures or transcripts; never read
  credential stores, acquire cloud identities, or call production services from an authoring session.
- Never weaken assertions, lint rules, type checks, or policy gates to pass; fix the cause or report the gap.
- Use focused checks while iterating and the owning gate before handoff.
- Publication, deployment, destructive actions and global setup changes need an explicit operator workflow.
- Report exact checks and separate inspection from validation. Start a stopped local service (`docker desktop start`)
  and rerun before calling a check or runtime unavailable; never skip a hook.
