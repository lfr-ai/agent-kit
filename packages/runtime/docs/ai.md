# Async text inference and bounded agents

An opt-in adapter over the official `openai` Python SDK, used against the Azure
OpenAI / Microsoft Foundry **v1** API or an explicitly configured LiteLLM
gateway, independent of health and identity. No in-process LiteLLM dependency,
additional provider SDK, proxy service or deployment resource is included.

`TextGenerator.generate` sends the caller's role-tagged text messages to the
configured chat completions operation and returns one text result. The
caller supplies the complete context for each call; the generator keeps no
session or conversation history and does not provide an interactive chatbot or
agent. A **ChatClient** describes this role-tagged conversation interface, not
a stateful chat UI. **LLM** describes the model capability, not another SDK or
framework. The existing public `TextGenerator` name and types are unchanged.
Here, `model` selects an Azure deployment or a gateway job alias. See Microsoft's
[chat-model guidance](https://learn.microsoft.com/azure/foundry/openai/how-to/chatgpt)
and [v1 API documentation](https://learn.microsoft.com/azure/foundry/openai/api-version-lifecycle).

## Dependency and import boundary

The runtime `ai` extra constraint is `openai>=2.54,<3`; the locked
maintainer selection is `openai==2.54.0`. The SDK speaks the OpenAI wire
protocol only and pulls in no other cloud provider's SDK. Re-run the repository
dependency audit (`task verify -- dependencies`) before changing these
constraints or pins.

Importing `platform_kit_runtime` or `platform_kit_runtime.ai` does not import
the SDK. `create_text_generator` loads it; absent or incompatible optional
dependencies raise `AIDependencyError`. The runtime does not change environment
variables, SDK globals, log levels or callbacks.

## Public interface

Microsoft Entra (keyless, managed identity) authentication is the recommended
path for Azure OpenAI and Microsoft Foundry, including resources that set
`disableLocalAuth=true`:

```python
from contextlib import AsyncExitStack

from azure.identity.aio import ManagedIdentityCredential, get_bearer_token_provider

from platform_kit_runtime.ai import (
    AIMessage,
    AIRole,
    TextGenerationConfig,
    TextGenerator,
    TextRequest,
    TextResult,
    create_text_generator,
)


def build_generator(
    *, stack: AsyncExitStack, credential: ManagedIdentityCredential
) -> TextGenerator:
    return create_text_generator(
        stack=stack,
        config=TextGenerationConfig(
            entra_authentication=True,
            model="openai/<deployment>",
            api_base="https://<resource>.openai.azure.com/openai/v1/",
            timeout_seconds=30.0,
            num_retries=0,
        ),
        token_provider=get_bearer_token_provider(
            credential, "https://ai.azure.com/.default"
        ),
    )


async def answer(generator: TextGenerator, question: str) -> TextResult:
    return await generator.generate(
        request=TextRequest(
            messages=(AIMessage(role=AIRole.USER, content=question),),
            max_output_tokens=1024,
        )
    )
```

Enter `ManagedIdentityCredential(client_id=...)` on the application's
`AsyncExitStack` before calling `build_generator`. The stack closes the SDK
pool first and the credential second, including on failed startup.
For local development, use `DefaultAzureCredential` from `azure.identity.aio`
with `AZURE_TOKEN_CREDENTIALS=dev`, which limits the chain to developer sign-in.
Grant the identity **Cognitive Services OpenAI User** (or an equivalent data
role) on the resource. API-key configurations pass `api_key=...` and no
`token_provider`, only where Azure permits key authentication; see the provider
configuration below.

Construct once and reuse the returned `TextGenerator`. The factory makes no
inference request. Application code can inject any implementation of the
protocol, including a fake for offline tests.

All configuration, message, request, result and usage records are frozen,
keyword-only and slotted. Secrets, model selectors, endpoint/version details,
messages and generated text are excluded from their representations.

### Provider configuration

Direct Azure calls accept `azure/<deployment>`, `azure_ai/<deployment>` and
`openai/<deployment>`. Optional gateway calls accept `gateway/<job-alias>`.
Other route prefixes and unprefixed model names raise `AIConfigurationError`
before the SDK loads. Job aliases are vendor-neutral: there is no model/vendor
registry or allowlist in the runtime.
`api_base` is required for every route, so configuration without it raises
`AIConfigurationError` before any client exists; the SDK never falls back to
an ambient or public base URL. The fixed error message never contains the
selector, endpoint or key.

All three direct selectors reach the same Azure OpenAI v1 chat completions API through
one `AsyncOpenAI` client; the prefixes are kept so existing configuration stays
valid. The deployment name after the prefix is sent as the `model` value. The
v1 endpoint also serves compatible Foundry models sold by Azure (non-exhaustive
examples include DeepSeek, Llama and Grok). **Azure OpenAI v1 does not serve
Claude.** Azure hosting alone does not imply protocol compatibility.

- Azure OpenAI or Microsoft Foundry with Microsoft Entra (recommended): set
  `entra_authentication=True`, `model="openai/<deployment>"` and
  `api_base="https://<resource>.openai.azure.com/openai/v1/"` (or
  `https://<resource>.services.ai.azure.com/openai/v1/`), and pass a
  `token_provider` to `create_text_generator`. The base must be HTTPS with the
  exact `/openai/v1/` path; `api_key` must be absent, and a
  mismatch between the flag and the token provider raises
  `AIConfigurationError` before the SDK loads. The SDK awaits the provider
  before every request attempt, including its retries, within the total
  deadline and sends the token as `Authorization: Bearer`. Token acquisition
  failures and invalid tokens become `AIAuthenticationError`; token timeouts
  become `AIUnavailableError`. Microsoft Learn's v1 SDK examples request the
  `https://ai.azure.com/.default` scope, and the v1 REST reference lists
  `https://cognitiveservices.azure.com/.default`; choose one per deployment.
- Azure OpenAI or Foundry with a key, only where local authentication is
  enabled: use `model="azure/<deployment>"` or `model="azure_ai/<deployment>"`,
  an explicit API key and the resource endpoint, such as
  `api_base="https://<resource>.openai.azure.com"`. The adapter calls
  `<scheme>://<host>/openai/v1/` on that endpoint. Any path in `api_base`,
  such as an API Management prefix, raises `AIConfigurationError` instead of
  being dropped. Use the explicit `gateway/` route for LiteLLM compatibility,
  not a rewritten Azure resource endpoint. The key is sent as
  `Authorization: Bearer`, which the v1 API
  accepts, never as an `api-key` header.
- `openai/<deployment>` with a key requires an `api_base` whose path is
  exactly `/openai/v1/`, so public OpenAI-compatible APIs such as
  `https://api.openai.com/v1` are rejected. Host names are not checked, but
  accepting a URL shape does not establish that its service implements the
  required Azure v1 chat contract. The only exception is loopback development
  (`localhost`, `127.0.0.1`, `::1`), where any path and plain HTTP are accepted
  for a local OpenAI-compatible server.
- `api_version` is optional in direct Azure modes. The v1 GA API needs no dated
  version, so only `preview` (preview features) and `latest` are accepted and
  forwarded as the `api-version` query parameter; dated values such as
  `2024-10-21` raise `AIConfigurationError`.
- API-base URLs cannot contain user information, query parameters or fragments,
  including an empty `?` or `#`.
  Endpoints and credentials are trusted operator configuration, not user input.
- A direct deployment must support the v1 chat completions
  interface and return text plus token usage. The output cap is sent as
  `max_completion_tokens`, preserving the direct contract and support for
  reasoning models (o-series, gpt-5) that reject `max_tokens`. Qualify this
  parameter against the selected deployment; Azure hosting does not prove
  every model supports it. Unsupported parameters/models produce explicit
  failures, not parameter dropping or routing implemented by this runtime.

### Optional LiteLLM gateway

Select `model="gateway/<job-alias>"`, supply a nonblank virtual key as `api_key`,
and set an explicit HTTPS `api_base` ending in `/v1` or `/v1/`. A legitimate
prefix is preserved, for example `https://gateway.example/team-a/v1/`.
HTTP is accepted only on loopback hosts, still with the required v1 suffix.
The base is passed unchanged to the same SDK; it appends `chat/completions`.
No `/openai` path is added. User information, query parameters and fragments
remain forbidden. `api_version`, Entra mode and a token provider are rejected;
gateway upstream credentials belong to its operator, not this client.

```python
generator = create_text_generator(
    stack=stack,
    config=TextGenerationConfig(
        model="gateway/review-job",
        api_base="https://gateway.example/team-a/v1/",
        api_key=virtual_key,  # Resolve from the application's approved secret store.
    ),
)
```

The wire `model` is the complete suffix (`review-job`), not `gateway/review-job`.
Gateway requests send `max_tokens`; direct Azure requests retain
`max_completion_tokens`. Both preserve every message, including `system`, and
send `n=1`, `stream=False`. Parsing, usage requirements, deadlines, cancellation,
error handling and per-client credential isolation are shared, not reimplemented.
Embedding configuration remains direct Azure only.

The separate LiteLLM proxy performs real upstream provider translation. Its
reviewed configuration must route aliases to approved Azure-hosted deployments,
with explicit upstream endpoints, credentials and residency controls. The client
cannot establish Azure residency from an alias or gateway URL. Adding models
behind compatible, reviewed Azure routes requires configuration and evaluation,
not application-code changes. Provider names in guidance (OpenAI, Claude,
Mistral and others) are **non-exhaustive examples**, not an allowlist or a claim
that every protocol is supported. In particular, Claude needs the separately
reviewed LiteLLM `azure_ai/claude...` upstream route and its provider-specific
protocol/path, not the Azure OpenAI v1 endpoint. Follow the portable
[`kit-llm-client` guidance](../../ai/.apm/skills/kit-llm-client/SKILL.md) and
verify the selected proxy release and upstream route.

### Configuration requirements

The runtime calls the optional `openai` Python SDK directly and accepts only the
direct Azure routes and the explicit optional gateway contract above. Missing
`api_base` and dated API versions fail validation. A valid configuration
follows these rules:

1. Use `azure/<deployment>` for Azure OpenAI,
   `azure_ai/<deployment>` for Foundry, or `openai/<deployment>` only when
   configuring the full Azure `/openai/v1/` base (including the Entra example).
   The suffix is an Azure deployment name, not a general provider/model route.
   For a separately operated LiteLLM proxy, use `gateway/<job-alias>` instead.
   Do not put a vendor route in application code; configure its upstream on the proxy.
2. Set `api_base` explicitly. For `azure/` and `azure_ai/`, use the Azure
   resource origin without a path; for `openai/`, use a URL whose path is
   exactly `/openai/v1/`. Only `gateway/` opts into a production generic `/v1`
   base, including legitimate path prefixes.
3. Omit dated `api_version` values for v1 GA. If needed, only `preview` or
   `latest` is accepted for direct Azure; Entra mode also permits either value.
   Gateway mode forbids every `api_version`, including an empty value.
4. Keep credentials explicit: use a caller-provided Entra token provider or
   an API key only where the Azure resource permits key authentication. The
   gateway requires an explicit virtual key and forbids Entra configuration.
   The runtime does not own LiteLLM's upstream routing, aliases or proxy policy.

Direct Azure mode avoids a proxy hop; gateway mode deliberately adds one without
adding another SDK or state/framework layer. Virtual-key management and centralized
policy remain proxy features; consult LiteLLM's
[proxy quickstart/client guidance](https://docs.litellm.ai/docs/proxy/quick_start)
and [virtual-key documentation](https://docs.litellm.ai/docs/proxy/virtual_keys).
No live gateway or upstream provider behavior is verified.

The runtime does not resolve environment variables itself, create or discover
credentials, or bundle self-hosted model servers. Microsoft Entra
tokens come only from the caller-owned `token_provider`; API keys only from
explicit configuration, and the base URL always comes from `api_base`. The
adapters pass the key and base URL explicitly and clear the organization,
project, admin key and webhook secret that the SDK reads from `OPENAI_ORG_ID`,
`OPENAI_PROJECT_ID`, `OPENAI_ADMIN_KEY` and `OPENAI_WEBHOOK_SECRET`. Because
`OPENAI_CUSTOM_HEADERS` can override the authorization header, constructing an
adapter while it is set raises `AIConfigurationError`. At `DEBUG`, the
`openai._base_client` logger of openai 2.x records request options, including
prompt messages (not keys or tokens); openai 3.x does not log them, and an
offline test pins both behaviors by installed major version. Keep the `openai`
logger and the SDK's HTTP client loggers (`httpx` and `httpcore` under 2.x;
`httpx2` and `httpcore2` under 3.x) at `INFO` or higher in any environment
that handles real prompts; those host-controlled facilities are outside this
library's logging boundary. Never enable exception-local-variable capture
for inference frames.

## Results, deadlines and failures

`generate(*, request: TextRequest) -> TextResult` is asynchronous. Its request
contains a nonempty tuple of text messages and a positive output token cap.
Roles are `system`, `user`, and `assistant`.

Calls explicitly set nonstreaming mode, one choice and the output cap; the
client carries the SDK timeout and retry count. There is no custom retry loop,
alternate-provider fallback, cost calculation or global callback. Retry count defaults to zero and
is bounded to three. A cooperative total deadline, including SDK retries, must
be positive and finite and cannot exceed 300 seconds.

Caller cancellation propagates as `asyncio.CancelledError`. Deadline expiry
cancels the awaited SDK operation and becomes `AIUnavailableError`. As with
Python cooperative cancellation generally, this is not a hard termination
guarantee: an already accepted remote request may outlive cancellation.
The runtime uses the SDK's connection pool, not a separate executor or background service.

The adapter validates the SDK's parsed `ChatCompletion` (its `model_dump()`),
not the original wire bytes. It requires exactly one assistant text choice, no tools,
function call or refusal, a `stop` or `length` finish reason, and nonnegative
integer usage counters whose total equals input plus output. Booleans are not
counts. Missing usage, missing content, unknown reasons and non-text results
fail; nothing is replaced with empty text or zero tokens.

An explicitly returned empty string remains an empty string. `length` is an
explicit truncated result, not silently relabeled success. `AIUsage` reports
input, output and total token counts; provider/model names and raw responses are
not copied into results.

| Exception | Meaning |
| --- | --- |
| `AIConfigurationError` | Invalid local configuration/request, or SDK `BadRequestError`, `NotFoundError` or `UnprocessableEntityError` |
| `AIAuthenticationError` | `AuthenticationError`, `PermissionDeniedError` (or HTTP 401/403), or a failed token |
| `AIUnavailableError` | Total deadline, `APITimeoutError`, `APIConnectionError`, `RateLimitError`, `InternalServerError`, HTTP 408/429/5xx or another `APIStatusError` |
| `AIProtocolError` | Unexpected SDK exception, malformed response, missing usage or unsupported non-text outcome |
| `AIDependencyError` | Optional SDK import failed or required SDK surface is absent |

All derive from `AIError`, with fixed messages and fixed `code` values. Errors
contain no provider messages, status bodies, URLs, credentials or text. The
adapter classifies vendor errors, exits their exception handler, then raises a
safe typed error chained to a new content-free `AIError`. The original vendor
exception and its context/cause chain are deliberately not retained, so normal
later exception logging cannot reintroduce their contents.

An `AIError` escaping an agent run produces one `ai.agent_failed` warning,
including failures in parallel specialists. Standalone text generation logs
`ai.inference_failed` instead. Both events carry only the fixed `ai_failure`
code, not exceptions or request/provider metadata. Caller cancellation is not
logged as a failure. Consumers own transport mapping.

## Bounded agents

Use `platform_kit_runtime.agents` only if a single text request is insufficient.
It needs the same `ai` extra, a tool-capable Azure OpenAI v1 deployment and a
separate [Microsoft-Decision-1.1 deployment](https://learn.microsoft.com/azure/foundry/foundry-models/how-to/use-foundry-models-microsoft-decision).
The latter answers a fixed `choice` question at
`/providers/microsoft/v1/systemone`. It does not call tools or generate text.
The [Azure OpenAI Decisions API](https://learn.microsoft.com/azure/foundry/openai/how-to/decisions)
is a different contract. Both services receive authorized input; review data
boundaries and spending limits **before** dispatch.

Enter these contexts once per serving lifespan, not once per request. Supply
a caller-owned managed identity, a keyless `TextGenerationConfig` as in the
example above (`num_retries=0`) and a `DecisionConfig` with the HTTPS resource
origin, deployment name and an evaluated threshold in `(0, 1]`.

```python
from contextlib import AsyncExitStack

from azure.identity.aio import ManagedIdentityCredential, get_bearer_token_provider

from platform_kit_runtime.agents import AgentRunner, DecisionConfig, open_agent_runner
from platform_kit_runtime.ai import TextGenerationConfig, create_text_generator


async def start_runner(
    *,
    stack: AsyncExitStack,
    credential: ManagedIdentityCredential,
    config: TextGenerationConfig,
    decision: DecisionConfig,
) -> AgentRunner:
    chat = get_bearer_token_provider(credential, "https://ai.azure.com/.default")
    classify = get_bearer_token_provider(
        credential, "https://cognitiveservices.azure.com/.default"
    )
    generator = create_text_generator(config=config, token_provider=chat, stack=stack)
    return await stack.enter_async_context(
        open_agent_runner(
            config=config,
            decision=decision,
            generator=generator,
            token_provider=chat,
            decision_token_provider=classify,
        )
    )
```

After authorization call `result = await runner.run(prompt=prompt)`. Keep the
stack open until all work finishes; then close it before closing the credential.
An explicit `review` or a selected probability **below** the threshold returns
`text=None`. Hand that result to a human; never retry it as direct generation.
Use the [offline calibration procedure](../../ai/.apm/skills/kit-decision-calibration/SKILL.md)
to compare review load with missed reviews on labeled examples.

| Effective route | Work after the one Decision request |
| --- | --- |
| `review` | None. The application owns the review queue. |
| `direct` | One generation with no tools. |
| `agent` | Up to three manager turns and two distinct read-only tools: `word_count`, `summarize`, `review`. |
| `fleet` | Two concurrent specialists summarize and critique the input; a third call synthesizes both. |

The `review` tool is a critique, not approval. Tool calls accept only `{}`;
the application binds the original prompt. It rejects duplicate IDs, repeated
tools, batches and unknown tools before execution. No recursive delegation,
writes, gateway fallback or automatic retries. The input limit is 16,000
characters; each chat generation is capped at 1,024 output tokens. All calls
share one cooperative deadline (default 30 seconds, maximum 300). A failed
specialist cancels its sibling; no partial synthesis. Invalid distributions,
malformed calls and truncated answers raise `AIProtocolError`, not `review`.
`AgentResult` reports the effective route, text, ordered manager tool names
and summed usage on success. It is not a billing ledger for failed attempts.

## Resumable jobs

Use `AgentJobs` for a known sequence of independent, read-only prompts that
outlives one request. It checkpoints **between** prompts, not inside a tool
loop. The model cannot append steps. For durable graph interrupts or external
effects choose a [workflow engine](../../ai/.apm/skills/kit-agent-systems/references/patterns-and-frameworks.md#long-running-execution)
instead. The [starter](../../starter/README.md#opt-in-to-agents) wires both
the request and worker lifespans when `ai_jobs=true`.

1. Install the `ai` and `database` extras through the application lock.
   Include `AGENT_JOB_METADATA` from `platform_kit_runtime.database` alongside
   `Base.metadata` in the application's Alembic `target_metadata` sequence.
   Review and apply the migration with the migration identity **before**
   enabling submission. Neither the API nor the worker creates the table.
2. The `agent_jobs` table stores **actual prompts and answers** in JSONB.
   Use only inputs approved for this storage. Restrict access, require TLS
   and encryption at rest, disable SQL parameter logging and enforce retention
   including backups. Never queue credentials, bearer tokens or request objects.
   Where raw persistence is prohibited, use an `AgentJobStore` backed by
   approved protected content storage instead. Do not enable this adapter.
3. Construct the service once per process with the active database and runner:

   ```python
   from platform_kit_runtime.agents import AgentJobs
   from platform_kit_runtime.database import PostgreSQLAgentJobStore

   jobs = AgentJobs(
       store=PostgreSQLAgentJobStore(sessions=database.sessions), runner=runner
   )
   ```

4. After authorization, supply `job_id` (a stable UUID), `tenant_id` and
   `subject_id` (verified claims) to `await jobs.submit(..., prompts=prompts)`,
   `await jobs.status(...)` and `await jobs.cancel(...)`. Only the original
   owner can replay the same ordered tuple and timeout without extending its
   deadline. Conflicts, missing jobs and owner mismatches raise `AgentJobError`.
   Return only the authorized fields; `repr` suppression is not serialization
   protection. Apply tenant quotas, content controls and admission limits
   before submission.
5. Run `await jobs.work_once()` from a separate scheduled worker. A short
   transaction claims one pending step by version. No connection is held
   during inference. One successful step stores its result, resets attempts
   and requeues remaining work. No work or a lost race returns `None`.
   Recovery requires lease expiry on both clocks. A malformed checkpoint
   in the current schema is marked failed by version and raises `AgentJobError`.
   Alert an operator to inspect it under the same access controls. Its original
   payload is retained, not silently repaired or replayed.

| Boundary | Behavior |
| --- | --- |
| Submission | 1-32 ordered prompts, each at most 16,000 characters. The entire job expires after 3,600 seconds by default (1-86,400 accepted). |
| Execution | One runner call per attempt, at most 300 seconds. The lease is at most 330 seconds, capped by job expiry. Synchronize application and database clocks. |
| Worker loss | Caller cancellation propagates. After lease expiry, the first uncommitted step can run again, up to three claims per step. This can repeat a paid call. |
| Terminal state | `succeeded`, `failed`, `review` or `cancelled`. Provider errors fail the job. Review stops the sequence; there is no implicit human approval or resume. |
| Owner cancellation | A new version fences late results. It cannot retract an accepted remote request. On a version race read the current status before deciding whether to cancel again. |

The store is not a distributed scheduler, a billing ledger or an exactly-once
effect engine. The worker identity processes eligible jobs across owners.
Use one approved trust boundary per queue. If authorization must be refreshed
before each step, enforce that in the consumer before accessing protected
input; do not substitute a stored token. Keep incompatible releases on
separate queues or drain before changing prompt, model or tool contracts.

## Offline verification and source grounding

Tests mock SDK/network boundaries and use only synthetic values. The
`test_ai_sdk.py` cases additionally drive the installed SDK's real client,
response models and exception classes through an offline `httpx.MockTransport`,
checking direct and gateway URLs, authorization headers, `api-version` rules, request bodies,
retries with per-attempt token renewal, and error mapping; they skip explicitly
when the dependency owner has not provisioned the SDK. These tests do not
certify live credentials, provider reachability, model quality or deployment
behavior. Client wire tests do not run a LiteLLM proxy or prove its upstream
translation. Qualify that separate hop with the reviewed proxy version, Azure
deployment and representative evaluations before use.

SDK references (3.x is outside the current package constraint):

- [openai 2.54.0](https://pypi.org/project/openai/2.54.0/) and
  [openai 3.60.0](https://pypi.org/project/openai/3.60.0/) on PyPI, and the
  [openai-python repository](https://github.com/openai/openai-python):
  `AsyncOpenAI(api_key=..., base_url=..., timeout=..., max_retries=...,
  default_query=...)` accepts `api_key: str | Callable[[], Awaitable[str]]`
  and awaits a callable before each request attempt; errors derive from
  `APIError`, with `APIStatusError` subclasses per HTTP status and
  `APITimeoutError` subclassing `APIConnectionError`.
- [openai 3.0.0 release notes](https://github.com/openai/openai-python/releases/tag/v3.0.0):
  the only breaking change makes HTTPX2 the default client and stops installing
  `httpx`. The runtime passes no custom HTTP client, transport or configuration
  object to the SDK; the `auth` extra declares
  its own `httpx` dependency. The offline wire tests inject an `httpx` client
  with a mock transport, so they do not exercise the SDK's default HTTPX2
  transport.

Microsoft Learn:

- [Azure OpenAI v1 API](https://learn.microsoft.com/azure/foundry/openai/api-version-lifecycle):
  the `/openai/v1/` base on `openai.azure.com` and `services.ai.azure.com`, no
  required API version, `AsyncOpenAI` with a token-provider `api_key`, and
  Foundry models sold by Azure through the same chat completions API.
- [Switch between OpenAI and Azure OpenAI endpoints](https://learn.microsoft.com/azure/foundry-classic/openai/how-to/switching-endpoints):
  `get_bearer_token_provider` with the `https://ai.azure.com/.default` scope
  and deployment names as the `model` value.
- [Role-based access control for Azure OpenAI](https://learn.microsoft.com/azure/foundry-classic/openai/how-to/role-based-access-control):
  the **Cognitive Services OpenAI User** data role.
- [Configure keyless authentication for Foundry Models](https://learn.microsoft.com/azure/foundry/foundry-models/how-to/configure-entra-id):
  Microsoft Entra authentication and disabling key-based access.

Existing APM `kit-llm-client` guidance informed the inward port boundary and
privacy tests. Its custom retry/policy stack, model registry, raw exception
chaining and response fallbacks are intentionally not copied into this bounded
runtime capability.
