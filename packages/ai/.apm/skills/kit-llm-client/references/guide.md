# LLM client integration guide

## Purpose

Integrate Azure OpenAI and Foundry models behind an application boundary with
explicit budgets, deadlines, typed errors, validated outputs, and privacy
controls. This guide maps the references and copyable assets of the skill.

## References

| Topic | Reference |
| --- | --- |
| Port design, model aliases, gateways, credentials, fallbacks | [provider-abstraction.md](provider-abstraction.md) |
| Deadlines, retry classification, backoff, rate limits, circuit breaker | [reliability.md](reliability.md) |
| Schemas, parsing, repair, business validation, tool calls | [structured-output.md](structured-output.md) |
| Tokens, cost, budgets, logging, redaction, tracing, prompt versions | [accounting-and-observability.md](accounting-and-observability.md) |
| Evaluation sets, graders, reporting, gates | [evaluation.md](evaluation.md) |
| Langfuse-managed prompts, version pins, rollout labels, cache and failure policy | [prompt-management.md](prompt-management.md) |

## Assets and copy targets

| Template | Copy to | Depends on |
| --- | --- | --- |
| [core.py.template](../assets/core.py.template) | `chat/core.py` | stdlib |
| [policies.py.template](../assets/policies.py.template) | `chat/application/policies.py` | core |
| [structured_output.py.template](../assets/structured_output.py.template) | `chat/infrastructure/structured_output.py` | core, pydantic 2 |
| [redaction.py.template](../assets/redaction.py.template) | `chat/application/redaction.py` | stdlib |
| [fake_chat.py.template](../assets/fake_chat.py.template) | `chat/testing.py` | core |
| [azure_openai.py.template](../assets/azure_openai.py.template) | `chat/infrastructure/azure_openai.py` | core, `openai>=2`; `azure-identity` for Entra tokens |
| [managed_prompts.py.template](../assets/managed_prompts.py.template) | `chat/application/managed_prompts.py` | core, stdlib |
| [langfuse_prompts.py.template](../assets/langfuse_prompts.py.template) | `chat/infrastructure/langfuse_prompts.py` | managed prompts, consumer SDK facade |
| [llm_request_template.json.template](../assets/llm_request_template.json.template) | design review or fixture | none |

Create empty `__init__.py` files in `chat/`, `chat/application/` and
`chat/infrastructure/`. Copy tests to `tests/chat/` as their template
docstrings specify and run `python -m pytest --import-mode=importlib tests/chat`
from the consumer project root, with the project root on `PYTHONPATH`.

Tests: [policies](../assets/test_policies.py.template),
[structured output](../assets/test_structured_output.py.template),
[Azure OpenAI client](../assets/test_azure_openai.py.template),
[prompts and redaction](../assets/test_prompt_and_redaction.py.template),
[managed prompts](../assets/test_managed_prompts.py.template).
None of them sends a model request.

### Migration from copied `llm/` files

Move `llm/port.py` to `chat/core.py`, `llm/policies.py` to
`chat/application/policies.py`, `llm/structured.py` to
`chat/infrastructure/structured_output.py`, `llm/redaction.py` to
`chat/application/redaction.py`, `llm/fakes.py` to `chat/testing.py`,
`llm/managed_prompts.py` to `chat/application/managed_prompts.py`, and the
`llm/adapters/azure_openai.py` and `llm/adapters/langfuse_prompts.py` files to
the corresponding `chat/infrastructure/` paths. Update all imports and rename
`LLMClient` to `ChatClient`, `ResilientLLMClient` to `ResilientChatClient`,
`ScriptedLLMClient` to `ScriptedChatClient`, and `AzureOpenAIAdapter` to
`AzureOpenAIChatClient`. Copy the updated tests as well. There are no forwarding
shims; consumers must update their own copied code together. The policy logger
name changes from `llm.policies` to `chat.application.policies`; its `llm.call`
event remains unchanged. Error and request/result type names remain unchanged.
For compatibility, the scripted fake's exhaustion error text still says
`ScriptedLLMClient`.
Previously copied `llm/adapters/litellm.py` has no drop-in replacement here:
the Azure OpenAI client has different configuration and supported services.
Consumers migrating from it must review provider routing, error mapping and
deployment settings separately rather than assume equivalent behavior.

Move any already-copied `chat/application/structured_output.py` to
`chat/infrastructure/structured_output.py` too, updating imports and its copied
tests. The Pydantic parsing and bounded schema-repair behavior are unchanged;
wire this framework-specific operation in composition, not by importing it
into application modules. Business validation remains application-owned.

When updating an existing copy, `complete_structured(max_repairs=...)` now
accepts only zero or one; callers requesting more must reduce that setting.
Azure refusals and non-text choices now raise typed errors instead of returning
empty text, and translated provider errors no longer retain the SDK exception.
Direct `CircuitBreaker` integrations must pass the token returned by
`before_call()` to `on_success()` or `on_failure()`, and call `on_abort()`
when an admitted call is abandoned. The wrapper handles this automatically.

Request timeouts and overall deadlines must be finite and positive, and
`max_concurrency` must be positive. The overall `asyncio.timeout` scope includes
capacity waits, provider calls and retry sleeps. Expiry raises a content-free
`LLMTimeoutError`; caller cancellation propagates unchanged. Cleanup releases
capacity and abandons half-open probes before returning. This is cooperative
cancellation: blocking code or a provider that suppresses cancellation can
overrun the deadline, and provider cleanup can delay its return. Retry timing
uses the injected clock; cancellation timers use the event loop's clock.

For a gateway's `/v1` URL, construct `AsyncOpenAI` from gateway settings and
inject its create callable; the Azure-only factory requires `/openai/v1/`.
The adapter's historical `AzureOpenAIChatClient` name is preserved; its injected
operation also serves the gateway without duplicating response/error parsing.
Gateway settings now copy to `chat/infrastructure/gateway.py`; retain the
`LLM_GATEWAY_` environment prefix. The URL loader accepts a root or a single
final `/v1` and rejects URL extras and malformed authorities.
See [gateway wiring and runtime limits](provider-abstraction.md#gateway-options).

## Acceptance gates

- Application code depends only on the port; provider SDKs live in adapters.
- Every request has an output cap, a per-attempt timeout, and an overall deadline.
- Only transient errors are retried, with capped jittered backoff that honors
  Retry-After up to a limit; permanent errors are never retried.
- The estimated per-request token limit and recorded spend threshold are
  checked before dispatch; strict spend limits require additional coordination.
- Structured outputs are schema-validated, truncation and refusals are typed
  errors, and repair is bounded.
- Logs and traces carry metadata only; redaction guards remaining leak paths.
- Prompts are versioned and every completion is attributable to a prompt
  version and served model.

## Failure modes

- Silent retries that duplicate side effects or multiply cost.
- Prompts, completions or provider messages in logs or telemetry.
- Missing timeouts causing latency spikes and resource exhaustion.
- Schema-valid output accepted as true without business validation.
- Implicit fallback to a model or region with different data terms.

## Negative cases

Malformed JSON, truncated output, refusal, rate limiting with and without
Retry-After, provider outage, authentication failure, context too long,
budget exhaustion, circuit open, and cancellation.

## Scope and limits

The stateless message-based chat API stores no conversation state and provides
no chatbot UI or agents. LLM remains valid terminology for the model.
The assets cover the client boundary and are tested with fakes, including an
injected fake for the SDK's `chat.completions.create`. They do not certify a
model, a deployment's quotas, or output quality; consult the Azure OpenAI
documentation and run evaluations.

### Responses API

The adapter targets stateless Chat Completions. The Responses API
(`client.responses.create` on the same `/openai/v1/` endpoint) adds built-in
tools, background mode and server-side state; Azure retains response data for
30 days by default. To adopt it, add a separate adapter behind the same port:
send `store=False` unless retention is approved, cap output with
`max_output_tokens`, map `usage.input_tokens` and `usage.output_tokens`, and
reuse the typed error mapping. Background mode and `previous_response_id`
chaining need stored state, so keep them out of the port unless conversation
state is an explicit requirement.

## Sources

- [Microsoft: Azure OpenAI in Microsoft Foundry Models v1 API](https://learn.microsoft.com/azure/foundry/openai/api-version-lifecycle)
- [Microsoft: Azure OpenAI v1 REST reference, chat](https://learn.microsoft.com/rest/api/microsoft-foundry/azureopenai/chat)
- [Microsoft: Azure OpenAI Responses API](https://learn.microsoft.com/azure/foundry/openai/how-to/responses)
- [Microsoft: Azure OpenAI quotas and limits](https://learn.microsoft.com/azure/foundry/openai/quotas-limits)
- [OpenAI Python SDK](https://github.com/openai/openai-python)
