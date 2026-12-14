# Async text inference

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

The runtime `ai` extra constraint is `openai>=2.54,<4`; the exact reviewed
maintainer selection is `openai==3.60.0`. The SDK speaks the OpenAI wire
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


def build_generator(credential: ManagedIdentityCredential) -> TextGenerator:
    return create_text_generator(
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

Create `ManagedIdentityCredential(client_id=...)` in the application lifespan
and close it on shutdown, including failed startup; the runtime never closes it.
For local development, use `DefaultAzureCredential` from `azure.identity.aio`
with `AZURE_TOKEN_CREDENTIALS=dev`, which limits the chain to developer sign-in.
Grant the identity **Cognitive Services OpenAI User** (or an equivalent data
role) on the resource. API-key configurations pass `api_key=...` and no
`token_provider`, only where Azure permits key authentication; see the provider
configuration below.

Construct once within the application's lifecycle and reuse the returned
`TextGenerator`. Application code can inject any implementation of that Protocol,
or use `TextGenerationService(generator=...)` from `application.ai` for the same
safe diagnostic boundary. Neither the service nor its factory sends a request; the
generator owns one SDK client and its connection pool for its lifetime.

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
    config=TextGenerationConfig(
        model="gateway/review-job",
        api_base="https://gateway.example/team-a/v1/",
        api_key=virtual_key,  # Resolve from the application's approved secret store.
    )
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

### Compatibility and proxy migration

This is a breaking source/configuration change from the previous LiteLLM
adapter: that version accepted arbitrary nonblank LiteLLM model selectors,
allowed `api_base` to be omitted, and passed through dated `api_version`
values. The current runtime uses the optional `openai` Python SDK directly and
accepts the direct Azure routes and explicit optional gateway contract above;
missing `api_base` and dated API versions now fail validation. To migrate:

1. Replace each prior selector with `azure/<deployment>` for Azure OpenAI,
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
No live gateway or upstream provider behavior has been verified.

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
prompt messages (not keys or tokens); openai 3.x no longer logs them, and an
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
The runtime does not create its own executor, client pool or background service.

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

The application service logs one `ai.inference_failed` warning with the fixed
`ai_failure` code; it does not log exceptions or request/provider metadata.
Cancellation is not logged as a failure. Consumers own transport mapping; no
existing health/problem handlers are modified.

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

Inspected for openai 2.54.0 and 3.60.0:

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
  object to the SDK, so it needs no migration; the `auth` extra still declares
  its own `httpx` dependency. The offline wire tests inject an `httpx` client
  with a mock transport, so they do not exercise the SDK's default HTTPX2
  transport.

Microsoft Learn, inspected on 2026-11-23:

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
