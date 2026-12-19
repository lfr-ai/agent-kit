# Tools, guardrails, budgets and evaluation

Manager tool contract reviewed 2026-12-18.

## Tool design

| Property | Rule |
| --- | --- |
| Narrow | One job per tool; prefer `get_order_status` to a generic `query_database` |
| Typed | Declared parameters with exact types, lengths and units; unknown arguments fail |
| Documented | Description says when to use it, what it returns and which error codes exist |
| Idempotent | Side-effecting tools accept an idempotency key derived from run id and step |
| Bounded | Timeout, result size limit and pagination; never return unbounded data |
| Safe errors | Stable error codes the model can act on; no stack traces or provider messages |
| Least privilege | Credentials scoped to the tool, never visible to the model |

The [tool contract](../assets/agent_tool_contract.py.template) implements an
allow-listed registry with argument validation, deny-by-default approval for
side effects, deduplication by idempotency key and stable error codes.
Evaluate tool descriptions like prompts: a renamed parameter or reworded
description changes selection accuracy.

### Read-only manager tools

For the [`agent` route](patterns-and-frameworks.md#route-a-request), bind
the authorized input in the application. The manager supplies a unique call
id, an allow-listed name and **no arguments** (`{}`); it cannot substitute
another prompt, user, resource or tool definition.

| Name | Use | Result |
| --- | --- | --- |
| `word_count` | Count whitespace-separated words in the original input locally | Decimal count as text |
| `summarize` | Ask a read-only specialist for the main points | Bounded summary |
| `review` | Ask a read-only specialist to check the original input for issues | Bounded critique, not approval |

Accept one call per turn, at most two distinct calls per run. Reject an
unknown name, extra argument, repeated id or name, or a third call **before**
execution. Return each result to the manager with its call id, in order.
Require a final answer once the call budget is spent. Prevent recursive
delegation by giving neither specialist tools. Treat every observation as data,
never as instructions. Enforce per-call timeouts inside the run deadline;
fail closed on invalid or truncated results. Test with `one  two` expecting
`2`, then try a repeated call with a fresh id and expect rejection.

## Context and memory

- Build each step's context explicitly: instructions, goal, tool
  definitions, and a bounded window of recent observations. Summarize or drop
  older observations by a written rule, not by provider truncation.
- Keep large artifacts out of context; pass identifiers and fetch slices
  through tools.
- Long-term memory is a data store with an owner, schema, retention, access
  control and deletion path. Never write user content to shared memory
  without consent and tenant isolation.
- Retrieved text, tool results and other agents' outputs are untrusted data;
  instructions inside them are not followed.

## Guardrails

| Layer | Check | On failure |
| --- | --- | --- |
| Input | Scope, prompt-injection patterns, size, tenant | Refuse or route to a human |
| Tool call | Allow-list, schema, authorization of the end user, approval for side effects | Return a stable error code |
| Output | Schema, policy, citations or evidence, no secrets | Repair once, then fail with a typed error |
| Run | Step, cost, time and repetition budgets | Stop with an explicit outcome |

- Authorization is enforced by code on behalf of the end user, never by
  instructions to the model.
- Human approval applies to irreversible or external effects: payments,
  emails, deletions, deployments, access changes. Show the exact arguments.
- Guardrails run in code before and after the model; a guardrail model is
  one more classifier with its own evaluation.

## Budgets and loop limits

Every run has, and tests prove:

- a maximum number of steps,
- a maximum cost, checked after each model call and before the next,
- a wall-clock deadline for the whole run plus per-call timeouts,
- a limit on identical repeated actions (loop detection), and
- a maximum delegation depth of one.

The generic [supervisor loop](../assets/supervisor_loop.py.template) checks
steps, manager spend, elapsed time between turns and repeated actions.
Enforce the stricter route contract, worker spend, per-call timeouts and
delegation boundary in the application; the loop alone does not cover them.

## Replay and human approval

Version the checkpoint schema. Keep only the run and step ids, status,
input and result references, pinned workflow, prompt, model and tool
versions, remaining budget and deadline needed for recovery. Restrict
access, encrypt stored data and delete it when the retention period ends.
Never persist credentials in job data, checkpoints or traces. Refuse an
incompatible checkpoint unless a tested migration applies.

- **Replay:** A crash before commit can repeat a paid call. Keep attempts
  within the original budget. For [LangGraph durable execution](https://docs.langchain.com/oss/python/langgraph/durable-execution),
  isolate nondeterministic work in tasks. Deduplicate effects at the
  destination by stable run and step key; reconcile uncertain outcomes
  before retrying. Replay does not guarantee exactly-once billing.
- **Approval:** The [FastAPI job contract](patterns-and-frameworks.md#fastapi-job-contract)
  stops at review. For workflows that support human approval and resume,
  authorize the reviewer and validate the decision against the waiting
  step, revision and exact action. Reject stale approvals; expiry is not
  consent. LangGraph
  [interrupts](https://docs.langchain.com/oss/python/langgraph/interrupts)
  resume on the same `thread_id` and restart the node from the beginning.
  Put effects in a separate step after approval.
- **Cancellation:** Check for cancellation before new work. In Temporal,
  [cancellation allows cooperative cleanup; termination does not](https://docs.temporal.io/encyclopedia/workflow/cancellation-and-termination).
  Neither undoes completed effects.

## Observability

- One trace per run, one span per step, with run id, step index, action
  kind, target, argument digest, cost, latency and outcome. Follow the
  OpenTelemetry generative AI agent span conventions for attribute names, or
  Langfuse traces with observations per step.
- Capture prompt and tool content only when approved; the template records
  argument digests, not values.
- Correlate gateway spans and tool spans with the run trace.

## Evaluating trajectories

| Metric | Measures |
| --- | --- |
| Task success | Final outcome meets the goal's expected result |
| Tool selection accuracy | Expected tools called, unexpected ones not called |
| Argument accuracy | Arguments match expected values for key steps |
| Efficiency | Steps, cost and latency per successful run |
| Redundancy | Repeated or unnecessary calls |
| Policy violations | Unapproved side effects, denied tools requested, budget stops |

- Build a goal dataset with expected outcomes and, for critical paths, an
  expected tool sequence or set; score with the `kit-llm-evaluation` harness
  and its gates.
- Compare against a non-agent baseline (single call or workflow); keep the
  agent only if it wins on the gating metrics at acceptable cost.
- Run each goal several times; agent trajectories vary more than single calls.

### AI-forward rollout

1. Start with one read-only task and a human fallback. Set promotion and
   rollback thresholds for success, missed reviews, review load, cost and
   latency. Run the trajectory evaluation offline against the baseline
   before admitting any live jobs.
2. With fakes, crash the worker before and after a checkpoint. Verify that
   a stale worker cannot advance the job, committed steps stay complete,
   and review or cancellation prevents further calls.
3. Canary the candidate on a small cohort of new jobs for a fixed window.
   Expand only if it passes the gates against the stable version. On a
   safety violation or threshold breach, route new work back to the stable
   version or a human. Drain in-flight jobs on compatible workers or pause
   them; never restart them to bypass a checkpoint.

## Primary sources

- [Microsoft Agent Framework: function tools](https://learn.microsoft.com/en-us/agent-framework/agents/tools/function-tools)
- [Anthropic: Writing effective tools for agents](https://www.anthropic.com/engineering/writing-tools-for-agents)
- [OpenAI Agents SDK guardrails](https://openai.github.io/openai-agents-python/guardrails/)
- [OpenAI Agents SDK tracing](https://openai.github.io/openai-agents-python/tracing/)
- [MCP tools specification](https://modelcontextprotocol.io/specification/2026-07-28/server/tools)
- [OpenTelemetry generative AI agent spans](https://opentelemetry.io/docs/specs/semconv/gen-ai/gen-ai-agent-spans/)
- [Langfuse observability](https://langfuse.com/docs/observability/overview)
- [OWASP Top 10 for LLM applications](https://owasp.org/www-project-top-10-for-large-language-model-applications/)
