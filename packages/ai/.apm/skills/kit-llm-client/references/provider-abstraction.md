# Provider abstraction

Azure OpenAI and Microsoft Foundry are the only supported model services;
models from other clouds or direct vendor APIs are out of scope. API surfaces
vary by deployment: Azure OpenAI v1 does not serve Claude. Do not infer an
endpoint from a model being sold through Foundry. Models, API versions, SDKs and prices still
change faster than the features built on them. Put one narrow port between the
application and the model service, and keep the deployment choice a
configuration decision.

## Model, application and operations are different layers

An LLM is the model, including models optimized to accept chat messages.
A Foundry model deployment exposes inference; a chat API or playground is an
interface to that deployment, not a complete chatbot product. A chatbot adds
conversation behavior, user interaction and application controls. An agent adds
an execution/orchestration runtime that can use tools. Neither needs to train
its own model, and a chatbot need not be an autonomous agent.

The `ChatClient` contract is stateless: each call receives its complete message
sequence. It also serves non-conversational work such as classification,
extraction and summarization. It provides no conversation state, chatbot UI or
agent runtime. LLM remains a valid name for the model; `chat` names this
message-based API, not the model itself. Use responsibility names such as
`text_generation`, `conversation_service` or `chat_routes` for application layers.

LLMOps covers the lifecycle of LLM-powered systems: model/prompt versions,
evaluation, retrieval, deployment, safety, latency, cost and monitoring.
Microsoft also uses the broader term GenAIOps, including non-language
generative models. These disciplines include consuming hosted pretrained
models; training is optional. A client adapter alone is not an LLMOps system.
Keep deployment names and application aliases distinct from the underlying
model ID/version, and verify all three before claiming availability.

## Typed decisions

[Microsoft-Decision-1.1](https://learn.microsoft.com/en-us/azure/foundry/foundry-models/how-to/use-foundry-models-microsoft-decision)
returns typed answers, not prose, rationales or tool calls. Use a separate
decision port, not `ChatClient`. Generate a summary or explanation only
in a separate, permitted generation step.

| Question | Define in `questions` | Interpret the answer |
| --- | --- | --- |
| `choice` | Fixed criteria keyed by label, e.g. a route | One label and probabilities for all options. Use the selected label's probability for abstention. |
| `noul` | A yes/no question, e.g. "Does this require an external action?" with optional true/false criteria | Probability of true in `[0, 1]`. Tune a flagging threshold on labeled cases. Never use it as authorization. |
| `score` | Criteria ordered low to high, e.g. minor, moderate, major | Probabilities per level and their weighted mean of zero-based indices (here `0` to `2`). Rank by the score; it is not confidence. |

1. Start with the synthetic `decision_request.json.template` in
   `kit-agent-systems`. That router uses **only** `choice`; `noul` and
   `score` are alternatives for other tasks. Pin the question name, type,
   instructions and criteria together. Supply only approved text or JSON
   as `state`; never let it set questions, endpoint or deployment.
2. For an authorized deployment, POST JSON to the configured HTTPS Foundry
   resource endpoint plus `/providers/microsoft/v1/systemone`, not
   `/openai/v1/`. Set `model` to the **deployment name**, not the catalog
   id. Prefer Microsoft Entra authentication in the adapter. Keep credentials
   out of the body and logs. Bound state size, question count, response
   bytes, spend and time.
3. Map `answers` by question name, not position. For `answers.route`,
   require a known label and finite probabilities in `[0, 1]` for exactly
   the allowed options. Reject missing answers, wrong types and invalid
   ranges as protocol errors before dispatch. Do not repair with a chat call.
   Record usage and the returned model separately from the requested
   deployment; they need not share a name.
4. Test invalid responses and threshold boundaries with fakes. Tune on
   representative labels with `kit-llm-evaluation`; vary option order and
   wording. A well-formed probability is neither proof of safety nor a
   guarantee of calibration.

## The chat contract

[core.py.template](../assets/core.py.template) defines:

- `CompletionRequest`: operation name, model alias, messages, output token
  cap, temperature, per-attempt timeout, optional JSON schema, prompt name
  and version, and a correlation id. Invalid requests fail at construction.
- `Completion`: text, served model, finish reason, token usage, cost when
  known, latency, attempts, and safe metadata.
- A typed error hierarchy split into transient errors (timeout, unavailable,
  rate limited, circuit open) and permanent errors (invalid request, context
  too long, content filtered, authentication, budget, structured output).
- `ChatClient`: one async `complete` method that implementations, policy wrappers and
  fakes all implement.

Application code imports the core contract and application policies, not the
`openai` SDK. It never sees SDK exception types or chooses a concrete deployment.
`Role.SYSTEM` is an interface value, not a universal wire role. Claude's native
Messages API has top-level `system` and user/assistant messages; LiteLLM's
Claude route translates the OpenAI-shaped request. Qualify that translation,
temperature, token caps and JSON schema support per deployment. Do not blindly
enable sampling parameters or silently drop unsupported ones.

## Model aliases

Use aliases named for the job (`summarizer`, `classifier`, `extractor`). The
adapter maps aliases to Azure deployments from configuration
(`Deployment(name=..., reasoning=...)`). Benefits:

- Swapping a model version or deployment is a configuration change reviewed
  with an evaluation run, not a code search.
- Budgets, price tables and metrics key on stable names.
- A deprecated model is replaced in one place.

## Gateway options

| Option | What it gives | Costs |
| --- | --- | --- |
| Direct Azure OpenAI v1 adapter | Entra; minimum infrastructure | Deployment-specific features |
| LiteLLM proxy (`kit-llm-gateway`) | Shared keys, budgets, quotas, cache, routing | Operate and patch another service |
| Azure API Management | Limits, balancing, safety, private networking | Resource cost; region/tier constraints |

Whichever you choose, it sits behind the same contract; a gateway must expose a
compatible chat completions API and routing. The implementation in
[azure_openai.py.template](../assets/azure_openai.py.template)
calls `https://<resource>.openai.azure.com/openai/v1/` (or the
`services.ai.azure.com` equivalent) with `AsyncOpenAI`. The implementation
resolves aliases; its factory builds the SDK client with `max_retries=0` so
retries stay in one visible policy layer. The implementation sends
`max_completion_tokens` and no `temperature` to reasoning
deployments, passes a JSON schema when requested, and maps SDK exceptions to
the port's errors. Azure signals content filtering and context overflow as
HTTP 400 with error codes `content_filter` and `context_length_exceeded`; the
adapter maps those codes and exception types, never parses messages, and never
copies service error messages into its errors because they can echo prompt
content. Azure returns no price, so the adapter leaves `cost_usd` unset and the
explicit price table of `SpendBudget` prices each call.

The Azure factory validates HTTPS Azure hosts and the exact `/openai/v1/` path,
rejecting credentials, queries, fragments and malformed ports. The gateway
skill's `gateway_client.py.template` settings instead produce a `/v1` base URL.
For a gateway, construct `AsyncOpenAI` directly from its validated settings and
inject `client.chat.completions.create` into `AzureOpenAIChatClient`, with
deployment names mapped to gateway aliases. The class name does not restrict
URLs: its injected operation is not Azure-URL-specific.
Parsing, refusals and typed errors have one implementation. Do not pass that
`/v1` URL to the portable Azure factory. The runtime facade has a separate,
explicit `gateway/<job-alias>` mode: supply its virtual key and a full HTTPS
base ending in `/v1` or `/v1/`; path prefixes are preserved. That mode rejects
Entra token providers and API-version settings. Only the runtime's direct
selectors retain the non-loopback `/openai/v1/` restriction.
Confirm gateway request and error compatibility separately; no gateway is tested
by the offline fake.

```python
from openai import AsyncOpenAI
from chat.infrastructure.azure_openai import AzureOpenAIChatClient, Deployment

# Composition root: settings comes from chat.infrastructure.gateway.load_gateway_settings.
sdk = AsyncOpenAI(
    base_url=f"{settings.base_url}/v1",
    api_key=settings.api_key,
    timeout=settings.timeout_seconds,
    max_retries=0,
)
chat_client = AzureOpenAIChatClient(
    deployments={settings.model_alias: Deployment(name=settings.model_alias)},
    create=sdk.chat.completions.create,
)
```

Own and close the SDK client in application lifespan. LiteLLM remains an
explicit operator-owned proxy, never an in-process dependency or automatically
started service. The gateway skill documents the distinct Claude `/anthropic`
and Mistral inference routes and their unverified authentication/version limits.

## Credentials and configuration

- For the direct Azure v1 option, prefer Microsoft Entra ID: a managed identity in Azure through
  `ManagedIdentityCredential` or `DefaultAzureCredential`, wrapped by
  `get_bearer_token_provider(credential, scope)` from `azure.identity.aio`
  and passed as the client's `api_key`; `openai` 2.x accepts an async token
  callable there.
  Use the scope documented for the endpoint: `https://ai.azure.com/.default`
  in the v1 SDK examples, `https://cognitiveservices.azure.com/.default` in
  the v1 REST reference. Grant the identity Cognitive Services OpenAI User.
- Use an API key only where the resource still allows key authentication and
  policy permits it. Load it from the environment or a secret store at the
  adapter or gateway; never place it in request objects, prompts, logs, or
  aliases. Scope keys per environment and per service.
- Pin the `openai` SDK version and read its changelog for changes to
  defaults (retries, timeouts, parameter handling).

## Fallbacks and routing

Fallback to another model or deployment is a product decision: outputs differ
in quality, safety behavior, data residency and price.

- Route only between aliases that passed the same evaluation suite.
- Never fall back across a data-residency or contractual boundary implicitly.
- Record the served model on every completion (`Completion.model`) so quality
  incidents can be traced.
- Fall back on transient errors only; a content-filter refusal from one
  deployment is not a reason to try another.

## Data minimization

Send only what the task needs. Strip identifiers that do not change the
answer, keep untrusted input in the user message with clear delimiters, and
confirm the Azure data, privacy and abuse-monitoring terms for the data class
you send.

## Sources

- [Microsoft: chat models also support non-chat scenarios](https://learn.microsoft.com/azure/foundry/openai/how-to/chatgpt)
- [Microsoft: GenAIOps, sometimes known as LLMOps](https://learn.microsoft.com/azure/architecture/ai-ml/guide/genaiops-for-mlops)
- [Microsoft: MLOps and GenAIOps scope](https://learn.microsoft.com/azure/well-architected/ai/mlops-genaiops)
- [Microsoft: Azure OpenAI in Microsoft Foundry Models v1 API](https://learn.microsoft.com/azure/foundry/openai/api-version-lifecycle)
- [Microsoft: troubleshoot Azure OpenAI HTTP errors](https://learn.microsoft.com/azure/foundry/openai/how-to/troubleshoot-errors)
- [Microsoft: reasoning models and `max_completion_tokens`](https://learn.microsoft.com/azure/foundry/openai/how-to/reasoning)
- [OpenAI Python SDK error handling](https://github.com/openai/openai-python#handling-errors)
- [Microsoft: Azure OpenAI v1 REST reference, chat](https://learn.microsoft.com/rest/api/microsoft-foundry/azureopenai/chat)
- [Microsoft: switch to the v1 endpoint with Microsoft Entra ID](https://learn.microsoft.com/azure/foundry-classic/openai/how-to/switching-endpoints)
- [Microsoft: Azure OpenAI role-based access control](https://learn.microsoft.com/azure/foundry-classic/openai/how-to/role-based-access-control)
- [Microsoft: data, privacy and security for Foundry Models sold by Azure](https://learn.microsoft.com/azure/foundry/responsible-ai/openai/data-privacy)
- [Microsoft: AI gateway in Azure API Management](https://learn.microsoft.com/azure/api-management/genai-gateway-capabilities)
- [Microsoft: Claude's native Foundry Messages API](https://learn.microsoft.com/en-us/azure/foundry/foundry-models/how-to/use-foundry-models-claude)
- [LiteLLM: Azure-hosted Claude translation](https://docs.litellm.ai/docs/providers/azure/azure_anthropic)
- [OWASP Top 10 for LLM applications: sensitive information disclosure](https://genai.owasp.org/llmrisk/llm022025-sensitive-information-disclosure/)
