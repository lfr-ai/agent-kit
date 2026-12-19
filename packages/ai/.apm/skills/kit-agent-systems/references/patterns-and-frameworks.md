# Patterns and framework selection

Routing and orchestration evidence reviewed 2026-12-18.

## Start with the simplest shape

Agents trade latency and cost for flexibility. Add autonomy only when a
measured simpler shape fails the evaluation.

| Shape | Control flow decided by | Use when | Avoid when |
| --- | --- | --- | --- |
| Single model call | Code | One transformation with retrieval or examples | Several dependent decisions |
| Workflow: prompt chain | Code, fixed steps | Task decomposes into known steps with checks between | Step count depends on results |
| Workflow: router | Code after one classification | Distinct input categories need different prompts or models | Categories overlap heavily |
| Workflow: parallel fan-out | Code | Independent subtasks or voting over samples | Subtasks depend on each other |
| Workflow: evaluator-optimizer | Code with a bounded loop | Clear critique criteria and measurable improvement | No reliable critic |
| Single agent with tools | Model, within budgets | Open-ended steps over a small tool set | Tools have unbounded side effects |
| Supervisor with workers (orchestrator-workers) | Supervisor model | Subtasks unknown in advance and separable by skill or context | One context could hold the whole task |
| Handoffs | Current agent transfers control | Conversation moves between specialists, such as triage to billing | The caller needs one combined answer |

Rules that hold for every shape:

- Compare against one agent before splitting work. Workers never delegate;
  the manager owns verification and the final answer.
- Parallel fan-out bounds concurrency and total cost before launch.
- A handoff transfers explicit, validated state, not the whole transcript by
  default.
- Give [long-running execution](#long-running-execution) one owner for
  progress, retries and cancellation. Do not stack retry loops.

## Route a request

FastAPI's `ai_agents=true` opts into an internal handler, not a public
inference endpoint. It requires `ai_service=text`, `auth=entra-bearer` and
`iac=none`. Leave agent clients uninitialized when disabled. When enabled,
authorize the caller and bound the input before sending any data. Keep the
Decision deployment, generation deployment, deadline and confidence
threshold in trusted configuration. Start offline with fake clients.

Use the [Microsoft-Decision-1.1 request](../assets/decision_request.json.template).
Replace `example-router` with the configured deployment name and `state`
with the minimum permitted request text. Keep `questions` under application
control. The `kit-llm-client` provider guide owns the Decision protocol.
The example's intended label is `fleet`, not an observed prediction.

Validate the `choice` result before dispatch. Stop at `review` for an
explicit review decision or low confidence (selected probability below the
configured threshold). Reject malformed answers as protocol errors. Never
use a confident prediction to bypass caller permissions or data policy.

| Effective route | Execution after routing | Who finishes |
| --- | --- | --- |
| `direct` | One generation, no tools or workers | Generator |
| `agent` | A manager chooses whether to use `word_count` or call read-only `summarize` or `review` as tools | Manager checks the observations and answers |
| `fleet` | Code runs `summarize` and `review` in parallel on the same input, then joins both results | One synthesis call, no manager tool loop |
| `review` | Stop for human review; no generated answer, tool call or specialist | Human, outside the run |

The `review` **specialist** critiques the input; it cannot approve anything.
The `review` **route** runs neither specialist. Enforce the
[manager tool contract](tools-guardrails-and-evaluation.md#read-only-manager-tools)
in code. Reserve the whole fan-out budget before launch. On a failed,
missing or truncated branch, stop rather than synthesizing partial evidence.
Count routing and every downstream call, including failures, in the run budget.

In Microsoft Agent Framework for Python,
[`as_tool()`](https://learn.microsoft.com/en-us/agent-framework/agents/tools/#using-an-agent-as-a-function-tool)
exposes a specialist as a function tool. The manager retains control. Adapt
the exposed schema to the local contract rather than passing through a
model-written task. For a fixed fleet, use explicit fan-out and fan-in
in code or a
[workflow graph](https://learn.microsoft.com/en-us/agent-framework/concepts/workflows/).
Neither pattern requires adopting a new framework.

In the [OpenAI Agents SDK](https://openai.github.io/openai-agents-python/multi_agent/),
use agents as tools when the manager must verify and combine results. A
handoff changes who owns the answer. Apply authorization at each tool:
[input and output guardrails](https://openai.github.io/openai-agents-python/guardrails/)
on the first and last agents do not validate every intermediate call.

### When extra agents earn their cost

- [Towards a Science of Scaling Agent Systems](https://arxiv.org/abs/2512.08296)
  reports gains on decomposable work but losses on sequential planning and
  overhead on tool-heavy tasks. Compare both shapes on the same cases and
  budget rather than assuming more workers help.
- [Why Do Multi-Agent LLM Systems Fail?](https://arxiv.org/abs/2503.13657)
  groups failures into system design, inter-agent misalignment and task
  verification. Test the assignment, what each worker received and whether
  the manager checked the result, not just the final prose.

## Long-running execution

Choose by what must survive a restart, not just by elapsed time.

- **Single node:** Keep a bounded call in process if losing it is acceptable.
  Provider background mode can outlive the request for one response. Check
  storage terms with `kit-llm-client`; a response id is not a job checkpoint.
- **Application orchestration:** Persist progress across steps, worker loss
  or human waits. For an existing runtime, use `kit-langgraph` for graph
  pauses or `kit-temporal` for durable external operations. Their checkpoints
  and histories are not interchangeable. On Azure Functions, see Microsoft's
  [durable agent guide](https://learn.microsoft.com/en-us/agent-framework/user-guide/agents/agent-types/durable-agent/create-durable-agent).
- **Native coding sessions:** Resume repository work through the coding
  host under its own controls. Neither the session nor its transcript is
  an application worker, checkpoint or authorization to act.

For [Microsoft Agent Framework checkpoints](https://learn.microsoft.com/en-us/agent-framework/user-guide/workflows/checkpoints)
keep executor identities and graph topology stable. For
[LangGraph interrupts](https://docs.langchain.com/oss/python/langgraph/interrupts),
resume with the same thread id and expect the interrupted node to restart.
Test recovery with an in-flight checkpoint, not just a fresh run. When an
external action loses its acknowledgement, check the destination by a durable
operation id before retrying; a checkpoint does not prove the action failed.

### FastAPI job contract

Check that the pinned starter supports `ai_jobs` before opting in.
`ai_jobs=true` requires both [`ai_agents=true`](#route-a-request) and
`data=postgresql`. Run a separate, finite worker that exits after bounded
work, not a loop in the API process.
[Azure Container Apps Jobs](https://learn.microsoft.com/en-us/azure/container-apps/jobs)
can host the worker; the contract includes no generated infrastructure.

1. Authorize submission, status and cancellation for the verified caller.
   Accept a bounded, ordered list of read-only prompts. The model cannot
   append steps or replace later prompts with its answers.
2. Lease the next unfinished step in PostgreSQL. Invoke `AgentRunner.run`
   once per step attempt. On `review`, record the halt for human handling;
   do not retry the prompt or run later steps.
3. Commit progress only under the current lease. After lease expiry, reject
   stale writes and recover at the first uncommitted step. Apply the
   [replay and approval rules](tools-guardrails-and-evaluation.md#replay-and-human-approval).

## Framework selection

Primary framework documentation rechecked 2026-11-02 (Microsoft Agent Framework
2026-11-24; CrewAI 2026-12-03). Select the existing
consumer stack first. No toolkit installs, popularity ranking or universal
framework set is implied.

| Existing option | Use for a demonstrated gap | Keep outside it |
| --- | --- | --- |
| Plain typed code | Fixed workflow, small tool set, bounded evaluator loop | No need to install an agent framework |
| LlamaIndex | Existing ingestion/index/retrieval pipeline and provenance | Resource authorization and domain records |
| DSPy | Optimizing a typed prediction program with a versioned metric/dataset | Production side effects and online train/test leakage |
| LangChain | Existing model/tool integrations or a standard agent loop | Provider policy, tool authorization and hidden retries |
| LangGraph | Explicit state, checkpoints, durable interrupts and approval | Non-idempotent effects inside replayed nodes |
| Microsoft Agent Framework (`agent-framework` 1.x, GA) | Azure/Foundry agents, typed graph workflows, checkpoints and human approval | Provider policy, tool authorization and domain records |
| CrewAI (`crewai` 1.x; Python >=3.10,<3.14) | Existing role-based crews or event-driven Flows | Tool authorization, durable state, provider policy and domain records |
| Temporal | Durable business operations across workers and long waits | Model/network calls in deterministic Workflow code |
| MCP | Tool interoperability across hosts | Control flow, authorization and durability |

Decision rules:

- Keep tools, prompts and policies in plain modules behind ports so the
  orchestration layer can be replaced; frameworks call them, not the reverse.
- Prefer plain code until a required feature (durable checkpoints, handoff
  tracing, protocol interoperability) would cost more to build than to adopt.
- MCP standardizes how tools are described and invoked across hosts; it does
  not decide control flow, budgets or approvals. Apply the same guardrails to
  MCP tools as to local ones, and treat tool descriptions from third-party
  servers as untrusted.
- A framework's supported Python range bounds the consumer's interpreter.
  CrewAI 1.15.48 (2026-12-02) declares `requires-python >=3.10,<3.14`, so a
  project that adopts it stays on Python 3.13; check `Requires-Python` on
  PyPI before moving to 3.14, and keep the agent runtime in its own
  deployable rather than holding back unrelated services.
- Pin framework versions, wrap them in an adapter, and keep the evaluation
  suite framework-independent so a migration can be measured.
- Start from the baseline dataset in the existing `kit-llm-evaluation` owner
  for DSPy optimization; use `kit-langgraph` when that runtime is selected. Keep
  training/validation/holdout separate and compare task success, cost and
  trajectory regressions before promotion. Do not create a duplicate
  `kit-evals` owner or add optional packages to this toolkit.
- Use framework callbacks/decorators only to connect native lifecycle hooks:
  tracing callbacks emit safe metadata, graph nodes call existing typed tools,
  DSPy modules express measured signatures. Never move access policy into a
  tracing callback or invent an abstraction solely to wrap a decorator.
- Temporal Activities may invoke the existing LLM port or an existing graph;
  keep Workflow code deterministic and record which layer owns approvals.

## Failure modes

- Multi-agent designs where agents repeat each other's work or contradict
  each other because roles overlap.
- Supervisors that loop delegating the same subtask.
- Frameworks adopted for one feature and then shaping the domain model.
- Hidden prompts inside framework defaults that change between releases.

## Primary sources

- [Microsoft: AI agent orchestration patterns](https://learn.microsoft.com/azure/architecture/ai-ml/guide/ai-agent-design-patterns)
- [Anthropic: Building effective agents](https://www.anthropic.com/engineering/building-effective-agents)
- [OpenAI: A practical guide to building agents](https://cdn.openai.com/business-guides-and-resources/a-practical-guide-to-building-agents.pdf)
- [OpenAI Agents SDK](https://openai.github.io/openai-agents-python/) and [handoffs](https://openai.github.io/openai-agents-python/handoffs/)
- [LangGraph overview](https://docs.langchain.com/oss/python/langgraph/overview)
- [Microsoft Agent Framework overview](https://learn.microsoft.com/agent-framework/overview/)
- [LangChain Python overview](https://docs.langchain.com/oss/python/langchain/overview)
- [DSPy optimization](https://dspy.ai/learn/optimization/overview/)
- [LlamaIndex framework](https://developers.llamaindex.ai/python/framework/)
- [Temporal durable AI](https://docs.temporal.io/ai)
- [LangChain multi-agent patterns](https://docs.langchain.com/oss/python/langchain/multi-agent)
- [CrewAI documentation](https://docs.crewai.com/),
  [installation and Python support](https://docs.crewai.com/en/installation),
  [flows](https://docs.crewai.com/en/concepts/flows) and
  [PyPI release metadata](https://pypi.org/project/crewai/)
- [LlamaIndex agents](https://developers.llamaindex.ai/python/framework/use_cases/agents/)
- [Model Context Protocol specification 2026-07-28](https://modelcontextprotocol.io/specification/2026-07-28)
