---
description: Apply to model orchestration, retrieval, queues, and AI-adjacent infrastructure.
applyTo: "**/*prompt*.py,**/prompts/**/*.py,**/*agent*.py,**/agents/**/*.py,**/ai_agents/**/*.py,**/*llm*.py,**/chat.py,**/chat/**/*.py,**/ai.py,**/*queue*.py,**/queues/**/*.py"
---

# AI boundaries

- Keep SDKs in infrastructure. Select by protocol, not Azure host: typed Decision requests are not chat completions.
- Bound tokens, concurrency, retries, queue depth, stream duration, resources and spend. Time out every provider call.
- Validate output schemas at each trust boundary. Reject malformed decisions; route low confidence to review.
- Keep agent and graph state typed and serializable; checkpoint only permitted data.
- Cap graph steps and recursion; define a failure exit.
- Queue identifiers, not large or sensitive payloads. Require idempotency, capped retries, backoff and a dead-letter path.
- Preserve retrieval provenance and enforce access rules before content reaches a model.
- Treat prompts, model responses, checkpoints, and queue payloads as sensitive data.
- By default, log identifiers, versions, token counts, and latency, not prompts or full provider responses.
- Enforce authorization and data policy outside the model. Never execute a proposed route or tool unchecked.
- Test routes, credentials, failures and output with fakes; mark unrun provider/cloud checks unverified.
- Use `kit-agent-systems`, `kit-langgraph`, `kit-llm-client` or `kit-task-queue` for the matching procedure.
