# LiteLLM proxy operation

Reviewed 2026-10-23 against the LiteLLM proxy documentation (latest release
observed: v1.106.2) and 2026-11-23 against its Azure OpenAI provider page.
Configuration keys change between releases; check the pinned version's
reference before relying on a key.
Route research updated 2026-11-24 using the official Azure AI/Anthropic pages
and LiteLLM v1.104.2 source (published 2026-10-08). This is configuration
evidence, not qualification of the operator's existing tag-and-digest image.
Keep that image unchanged until a separately approved audit/upgrade.
Langfuse callback, retry, cooldown and health-check defaults rechecked
2026-11-24 against LiteLLM v1.110.3 source, the latest stable release
(published that day, so still inside a 14-day adoption cooldown).

## Configuration sections

| Section | Owns | Notes |
| --- | --- | --- |
| `model_list` | Aliases (`model_name`) mapped to deployments (`litellm_params`) | Several entries with one alias form a load-balanced group |
| `router_settings` | Routing strategy, retries, timeout, cooldowns, fallbacks, Redis for shared state | Required for consistent limits across replicas |
| `litellm_settings` | Module settings: callbacks, cache, request timeout, parameter dropping, key bounds | `turn_off_message_logging` keeps content out of callbacks |
| `general_settings` | Master key, database, health checks, database overlay | `store_model_in_db: false` keeps the file authoritative |
| `environment_variables` | Values injected into the process | Do not put secrets here; use the deployment's secret store |

Any value can be an `os.environ/NAME` reference. Use it for every key,
password, database URL and endpoint that differs per environment.
With `store_model_in_db` enabled, database rows overlay the file for the
settings sections, so a file edit may not change the running value; keep it
disabled unless the admin UI is the deliberate source of truth.

## Aliases and routing

- Name aliases for the job (`chat-default`, `extract-strict`, `embed-default`);
  clients send aliases only. Map an alias to Azure OpenAI or Foundry
  deployments of reviewed model versions. Use the protocol-specific contracts
  below, not a blanket assumption that Foundry means Azure OpenAI v1.
- Put deployments with identical models and data terms under one alias and
  set `rpm` and `tpm` per deployment so the router can weigh them.

These examples are non-exhaustive, not a vendor/model registry. Additional
models on compatible, reviewed Azure routes require configuration and
evaluation, not application-code changes. The client sees only job aliases.
Unknown protocols still need explicit review; Azure hosting alone is not
evidence of wire compatibility.

| Deployment/API | LiteLLM route | Endpoint contract |
| --- | --- | --- |
| Azure OpenAI | `azure/<deployment>` | Reviewed Azure resource and API version; existing Azure refresh option |
| OpenAI v1-compatible | `openai/<deployment>` | Azure `/openai/v1/`; environment-referenced key |
| Azure-hosted Claude | `azure_ai/claude-<reviewed-deployment>` | Azure resource `/anthropic` |
| Azure Mistral example | `azure_ai/mistral-<reviewed-versioned-deployment>` | Azure serverless inference endpoint |

The Claude branch in inspected LiteLLM source selects its transform by the
substring `claude` in the deployment name. Keep the real deployment name
compatible; do not invent one or route via `azure/claude` or `anthropic/`.
Use `https://<resource>.services.ai.azure.com/anthropic`; the full
`/anthropic/v1/messages` path is also documented.
Claude's native API uses `/anthropic/v1/messages`, a deployment-name `model`,
top-level `system`, user/assistant messages and `anthropic-version: 2023-06-01`.
LiteLLM translates the OpenAI-shaped chat interface; that does not make native
system roles, temperature or schema parameters universal.

The Mistral example uses the selected deployment's
`https://<deployment>.<region>.inference.ai.azure.com/` endpoint. The name is
not proof of availability in a region or subscription. Direct `mistral/` is
outside the Azure-only policy.
The latest LiteLLM docs label Azure AI Foundry `/openai/v1` support **since
v1.112.0**; observed tags were prereleases, not the reviewed gateway image.
Do not use that newer endpoint path for these `azure_ai/` examples or infer it
from Microsoft's partner-model page calling Mistral a chat-completion model.

The checker validates literal URL authorities and protocol-specific paths,
including the serverless `.inference.ai.azure.com` suffix. It rejects queries
and fragments (even empty delimiters), userinfo, whitespace and invalid ports.
Environment references must name a variable; their values remain unverified.
It requires explicit credentials for non-`azure/` routes, rejects parameter
dropping and forbids configured content-policy fallbacks. This is not proof
that an endpoint is provisioned.

| Strategy | Use when | Caveat |
| --- | --- | --- |
| `simple-shuffle` (default) | Most cases; weighted by `rpm`/`tpm` when set | Not latency-aware |
| `least-busy` | Long-running requests with uneven duration | Needs shared state across replicas |
| `usage-based-routing` | Hard per-deployment quotas | Extra Redis traffic |
| `latency-based-routing` | Latency-sensitive interactive traffic | Can concentrate load on one region |

## Retries, timeouts, cooldowns and fallbacks

- Pick one retry layer. The proxy retries twice by default
  (`router_settings.num_retries`), so clients and the `kit-llm-client` policy
  wrapper do not retry the same call.
- Set a per-deployment `timeout` (and `stream_timeout` for streams) plus a
  global `router_settings.timeout` or `litellm_settings.request_timeout`.
- Cooldowns take a failing deployment out of rotation; keep them enabled in
  production. The default failure-rate rule skips aliases with one deployment,
  so set `allowed_fails` to switch to a per-minute failure count that also
  benches them, and `cooldown_time` (default 5 seconds) for how long.
- `fallbacks` cover rate limits and outages; `context_window_fallbacks` cover
  oversized prompts. Fall back only to aliases that passed the same
  evaluation suite and share residency and contractual terms.
- Avoid `content_policy_fallbacks` to another deployment: a refusal is a
  product outcome, not an outage.
- Validate fallbacks by inducing a real deployment error in a non-production
  environment; per-request mock flags are not honored by recent proxy releases.

## Azure authentication

- For `azure/` routes, prefer Microsoft Entra over keys: set
  `litellm_settings.enable_azure_ad_token_refresh: true`. LiteLLM then uses a
  service principal from `AZURE_TENANT_ID`, `AZURE_CLIENT_ID` and
  `AZURE_CLIENT_SECRET` when set, otherwise `DefaultAzureCredential`, which
  picks up a managed identity in Azure.
- The token scope defaults to `https://cognitiveservices.azure.com/.default`;
  override it per deployment with `azure_scope` only when Azure documents a
  different audience.
- Grant the gateway identity the Cognitive Services OpenAI User role on each
  resource it calls. Add `api_key: os.environ/AZURE_API_KEY` only for a
  resource that permits key authentication.
- Fallback deployments live on a second resource in the same data zone, with
  the same model version and content filter configuration.

For the optional Claude and Mistral examples, use explicit `api_key:
os.environ/...` references only where key authentication is allowed. Global
`enable_azure_ad_token_refresh` is not proven to refresh these routes.
An explicit `azure_ad_token` reference on `azure_ai/` is only an operator-owned,
renewed-token option after qualification; the checker does not prove refresh.

**Unverified auth differences:** Microsoft documents Claude keys as `x-api-key`
and Entra scope `https://ai.azure.com/.default`; LiteLLM documentation/source
also shows `api-key` and a cognitive-services token audience. Do not assume
these are equivalent or claim working key/Entra authentication from this
template. Before enabling a route on the existing image, an operator must
verify headers, audience, renewal, role/parameter translation, typed refusal
and unsupported-parameter failures against the selected Azure deployment.
Offline tests send no proxy-to-Azure requests and cannot resolve this conflict.

## Virtual keys, budgets and rate limits

- Virtual keys require `general_settings.master_key` and a database. Keep the
  master key for administration only; services use their own virtual keys.
- Create keys per service and environment with `/key/generate`: allowed
  `models`, `max_budget`, `budget_duration`, `rpm_limit`, `tpm_limit` and
  expiry. Group services into teams with team budgets when several share a
  quota.
- Cap what any key may request with
  `litellm_settings.upperbound_key_generate_params`.
- Budgets are enforced on recorded spend, which depends on accurate pricing
  data for each model; reconcile against Azure Cost Management.
- Rotate virtual keys like any credential; revoke on service retirement.

## Caching

- Exact-match response caching (`cache: true`, `cache_params.type: redis`)
  helps repeated deterministic calls such as embeddings and classification.
- Set a TTL; caching changes evaluation results and can serve one user's
  output to another for identical prompts. Scope or disable it for
  personalized or sensitive requests.
- Semantic caching trades correctness for hit rate; evaluate it like a model
  change before enabling it.

## Observability with Langfuse

- Use the `langfuse_otel` callback (`litellm_settings.callbacks`) with
  `LITELLM_OTEL_V2=true`. LiteLLM recommends it over the SDK-based `langfuse`
  callback, which still works but is not the documented path. Do not list
  both: each request would be logged twice.
- Credentials come from `LANGFUSE_PUBLIC_KEY` and `LANGFUSE_SECRET_KEY`. Always
  set `LANGFUSE_HOST`: without it `langfuse_otel` exports to the US cloud,
  while the old callback defaulted to the EU cloud. `LANGFUSE_BASE_URL` is not
  read. Self-hosted servers must serve `/api/public/otel/v1/traces`; Langfuse
  v2 servers answer 404.
- Set `LITELLM_OTEL_LANGFUSE_SPAN_SCOPE=llm_only`. The default `full` also
  exports HTTP, auth, database, cache and guardrail spans, multiplying
  ingestion, and its request root span can carry raw prompts once content
  capture is on.
- OpenTelemetry v2 captures no message content unless
  `OTEL_INSTRUMENTATION_GENAI_CAPTURE_MESSAGE_CONTENT` enables it. Keep
  `turn_off_message_logging: true` unless content capture was approved;
  metadata, tokens, cost and latency still arrive.
- Set `redact_user_api_key_info: true` so key hashes and user ids stay out of
  Langfuse metadata. OpenTelemetry v2 still stamps
  `litellm.metadata.user_api_key_*` span attributes; trim them with
  `LITELLM_OTEL_BAGGAGE_METADATA_KEYS` if they must not leave the proxy.
- Forward the application's W3C `traceparent` so gateway spans join the
  application trace; OpenTelemetry v2 ignores `trace_id`/`existing_trace_id`
  metadata.
- When migrating, re-register stored key or team `langfuse` callbacks as
  `langfuse_otel`, and expect renamed generations and usage fields; follow the
  migration guide below.

## Health and operation

- Orchestrators probe `/health/liveliness` and `/health/readiness`; neither
  calls a model.
- `/health` calls every model and costs tokens; prefer
  `background_health_checks` with an interval and `health_check_details:
  false` when the endpoint is broadly reachable.
- Pin the image by tag and digest; read release notes for changed defaults
  before upgrading, and run the gateway evaluation suite after.
- The proxy is another network service: keep it on a private network, put
  TLS in front, and restrict the admin UI.
- License: the repository mixes an MIT-licensed core with separately licensed
  enterprise features; confirm which features a deployment uses.

## Primary sources

- [Proxy configuration](https://docs.litellm.ai/docs/proxy/configs)
- [All settings reference](https://docs.litellm.ai/docs/proxy/config_settings)
- [Fallbacks, retries, timeouts and cooldowns](https://docs.litellm.ai/docs/proxy/reliability)
- [Virtual keys](https://docs.litellm.ai/docs/proxy/virtual_keys)
- [Budgets and rate limits](https://docs.litellm.ai/docs/proxy/users)
- [Caching](https://docs.litellm.ai/docs/proxy/caching)
- [Langfuse logging](https://docs.litellm.ai/docs/observability/langfuse_integration)
- [Langfuse callback to OpenTelemetry v2 migration](https://docs.litellm.ai/docs/observability/langfuse_to_otel_v2_migration)
- [OpenTelemetry v2 and the `langfuse_otel` preset](https://docs.litellm.ai/docs/observability/opentelemetry_v2)
- [LiteLLM v1.110.3 `langfuse_otel` source](https://github.com/BerriAI/litellm/blob/v1.110.3/litellm/integrations/langfuse/langfuse_otel.py)
- [Health checks](https://docs.litellm.ai/docs/proxy/health)
- [Production checklist](https://docs.litellm.ai/docs/proxy/prod)
- [LiteLLM Azure OpenAI provider](https://docs.litellm.ai/docs/providers/azure/)
- [LiteLLM Azure AI provider and Mistral example](https://docs.litellm.ai/docs/providers/azure_ai)
- [LiteLLM Azure-hosted Claude](https://docs.litellm.ai/docs/providers/azure/azure_anthropic)
- [Inspected LiteLLM v1.104.2 source](https://github.com/BerriAI/litellm/tree/v1.104.2/litellm)
- [Microsoft: use Claude in Foundry](https://learn.microsoft.com/en-us/azure/foundry/foundry-models/how-to/use-foundry-models-claude)
- [Microsoft: Claude models](https://learn.microsoft.com/en-us/azure/foundry/foundry-models/concepts/claude-models)
- [Microsoft: partner models, including Mistral](https://learn.microsoft.com/en-us/azure/foundry/foundry-models/concepts/models-from-partners)
- [Azure OpenAI role-based access control](https://learn.microsoft.com/azure/foundry-classic/openai/how-to/role-based-access-control)
- [Configure keyless authentication with Microsoft Entra ID](https://learn.microsoft.com/azure/foundry/foundry-models/how-to/configure-entra-id)
