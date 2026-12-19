# Agent Kit operating policy

Read [PROJECT.md](PROJECT.md) for commands and [llms.txt](llms.txt) for context.

## Scope

- Author reusable capabilities under `.apm/` and `packages/*/.apm/`.
- Keep runtime metadata and permissions in their native adapters.
- Generated capabilities are not independently authored copies.
- Keep project facts, credentials, personal memory, and proprietary content out
  of portable bundles.
- Review the owning source and test behavior before changing a policy.

## Working method

- Inspect relevant code and prior patterns before editing.
- Workers escalate questions. If real input is unavailable, report the blocked
  decision and pause dependent work. Auto-replies are not consent.
- Parallelize independent subagents without asking; small work stays direct,
  parallel writers own disjoint paths, and workers never delegate.
- Keep research downloads and temporary reports in absolute temporary/session
  paths, never in the repository. Retain source
  links and durable decisions in the relevant documentation; inspect root
  artifacts before handoff.
- Plan proportionately; iterate with `task check` or one focused test.
- Keep Task targets for recurring workflows; invoke individual gates through
  `task verify -- <gate>` and one-off tools directly. Rely on tool discovery and
  defaults; add an override only for an intentional, documented policy difference.
- For defects, reproduce the behavior, fix the cause, and retain regression tests.
- Explicitly report errors, unsupported runtime behavior, and unavailable checks.
- Do not weaken assertions, provenance, policy, or permission gates to pass.
- Change development tooling, dependency files, agent or editor settings, CI, hooks,
  and repository metadata only when the user explicitly authorizes that area;
  include indirect generator changes. Honor stricter native denials.
- Preserve correct existing comments; change them only when explicitly requested or
  when a related behavior change makes them inaccurate.
- Change dependencies only through `pyproject.toml` and `uv.lock`: run
  `uv add --no-sync` (Claude denies it; ask an operator), then
  `task verify -- dependencies` before syncing. Never run ad-hoc installers
  (`pip install`, `npx`, `uvx`).
- Git is read-only for agents in every repository: use only
  `diff`, `status`, `log`, `show`, `blame`, `ls-files` and `rev-parse`. Staging,
  commits, stash, branches, fetch, pull, push, pull requests and merges belong to
  the operator; hand back the diff and the exact commands. A shared guard hook
  enforces this.
- Propose commit messages as Conventional Commits (`fix(catalog): reject unknown
  fields`); the `commit-msg` hook runs `cz check` and rejects other shapes.
- Remote publication, user-global setup
  changes, resource deployment, and production data belong to approved operator
  workflows.
- The session hook is advisory context, not authorization or a sandbox.

## Code and boundaries

- Core is stdlib-only. Dependencies flow inward.
- Application owns selection and validation; Infrastructure owns files and
  processes; Composition wires collaborators. Command-line input/output lives in
  the maintainer entry points under `scripts/`, not in the package.
- Language rules live in path-scoped instructions (Python: `kit-python`).
- Keep types concrete, errors explicit, paths contained, and changes local.
- Prefer the simplest behavior-complete design for maintainability, readability
  and low cognitive load; retrieve task-relevant context on demand.
- Package code must work when installed away from its source checkout.

## Verification and handoff

- Before handoff run `task check` plus the tests and `task verify -- <gate>`
  covering the touched paths; run `task apm:smoke` after APM-facing changes.
  The full `task verify` belongs to CI and the operator: never block a
  session on it, and never rerun a passing suite to re-confirm it.
- Then have the read-only `kit-code-reviewer` role review the diff as a second
  pass; fix each finding or record why it stands.
- Audit existing owned outputs before any regeneration.
- Do not claim a native IDE, cloud, or model session was tested by a file test.
- Record only durable, evidenced lessons in `memories/`.
- Summarize changes, exact verification, limitations, and next actions.
- Make the last message the complete, self-contained answer: hosts collapse
  earlier turn text and render a completion tool's summary alone, so never
  point to text "above" or "below".
- End responses with a short `tldr;`.
