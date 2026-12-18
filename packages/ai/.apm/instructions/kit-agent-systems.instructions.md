---
description: Apply to agent loops and tool implementations exposed to language models.
applyTo: "**/agents.py,**/agent_jobs.py,**/agent_worker.py,**/agents/**/*.py,**/tools/**/*.py"
---

# Agent systems

- Treat routes, tool calls and worker results as untrusted data. Check caller access, allowed names and exact argument
  schemas in code; a model score never grants permission.
- Each tool has one narrow job, a documented description and error codes, a timeout, and a bounded result size.
- Return stable error codes to the model; never pass stack traces, provider messages or credentials into model context.
- Side-effecting tools take an idempotency key and require approval for irreversible or external effects;
  authorization is checked in code for the end user.
- Every agent run has step, cost, wall-clock and repeated-action limits, and each limit ends the run with an explicit
  outcome.
- Only the manager delegates. Keep specialists read-only, bound fan-out before launch and verify results before use.
- On a review route or low confidence, stop before generation or tool use. Reject invalid decisions; never guess a route.
- For durable work, bind ownership to verified identity, checkpoint each completed step and fence expired workers.
  A retry may repeat a paid call. Use `kit-task-queue` for delivery, leases and replay.
- Trace steps with ids, action kinds, targets and argument digests; capture prompt or tool content only when approved.
- Use the `kit-agent-systems` skill for pattern choice, tool contracts, budgets and trajectory evaluation.
