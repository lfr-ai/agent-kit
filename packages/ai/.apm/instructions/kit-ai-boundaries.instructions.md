---
description: Apply to model orchestration, retrieval, queues, and AI-adjacent infrastructure.
applyTo: "**/*prompt*.py,**/prompts/**/*.py,**/*agent*.py,**/agents/**/*.py,**/*llm*.py,**/chat.py,**/chat/**/*.py,**/ai.py,**/*queue*.py,**/queues/**/*.py"
---

# AI boundaries

- Keep SDKs in infrastructure; select the actual provider protocol, not merely its Azure host.
- Bound tokens, concurrency, retries, queue depth, stream duration, and total resource use; set an explicit timeout on
  every provider call.
- Validate model output against a schema at every trust boundary; a parse failure is an error, not a reason for
  unlimited retries.
- Keep agent and graph state typed and serializable; checkpoint only data you are allowed to retain.
- Make every graph loop terminate: cap steps and recursion and define an explicit failure exit.
- Make queued tasks idempotent, pass identifiers instead of large or sensitive payloads, and set retry limits with
  backoff and a dead-letter path.
- Preserve retrieval provenance and enforce access rules before content reaches a model.
- Treat prompts, model responses, checkpoints, and queue payloads as sensitive data.
- By default, log identifiers, versions, token counts, and latency, not prompts or full provider responses.
- Keep production authorization and data policy authoritative outside the model.
- Test routes, credentials, failures and output with fakes; mark unrun provider/cloud checks unverified.
- Use the `kit-langgraph`, `kit-llm-client`, or `kit-task-queue` skill for the matching procedure.
