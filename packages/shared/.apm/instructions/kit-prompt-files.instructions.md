---
description: Apply when writing or editing agent prompt files, instructions, skills, agent roles, or entry files such as AGENTS.md and CLAUDE.md.
applyTo: "**/*.prompt.md,**/*.instructions.md,**/SKILL.md,**/*.agent.md,**/AGENTS.md,**/CLAUDE.md"
---

# Agent configuration and prompt files

- Make user-invoked workflows prompt files and roles that need their own tools or context agents; keep instructions
  to always-true rules and move procedures, examples and long references into skills.
- Keep a prompt file to inputs, steps, gates and output; link the skill or instruction that owns a rule instead of
  restating it.
- Scope each instruction with the narrowest `applyTo` that matches its files; reserve `**` for one short safety file.
- Give each skill a `name` equal to its folder and a one-line description that starts with "Use when"; keep its
  resources inside the folder behind relative links that resolve.
- Write descriptions in the requester's words and name what distinguishes the item from its neighbors.
- Use only fields and glob syntax the target runtime version documents; treat unknown fields as errors, not hints.
- Keep model names, native tools, permissions and hooks out of portable text; host configuration grants them per
  role by least privilege, with destructive tools behind approval.
- Treat instructions as advisory; never claim they enforce access, isolation or approval.
- Measure always-on characters and keep volatile values such as dates, versions and task details out of them; do not
  claim token, latency or cost savings without a host measurement.
- Use the `kit-context-engineering` skill for budgets and placement, and `kit-project-memory` for decisions and lessons.
