# Model gateway guide

## Purpose

Run a model gateway that gives applications job-named aliases, central
credentials, budgets, rate limits, fallbacks and traces, without moving
application policy into the gateway. Calling the gateway from code stays in
the `kit-llm-client` skill: one port, typed errors, one retry layer.

## When not to add a gateway

| Situation | Prefer |
| --- | --- |
| One service, one Azure OpenAI v1 deployment, no shared quota | Direct `kit-llm-client` adapter |
| Several Azure regions/deployments; one service, no shared keys | `kit-llm-client` with deployment aliases |
| Several services share keys, budgets, quotas or audit | Self-hosted gateway (this skill) |
| Azure API Management already fronts the deployments with required controls | [AI gateway in Azure API Management](https://learn.microsoft.com/azure/api-management/genai-gateway-capabilities); keep the same port |

A gateway is another service to secure, patch, monitor and pay for. Add it
when its central controls are needed, not to avoid writing an adapter.

## References

| Topic | Reference |
| --- | --- |
| Config sections, aliases, routing, retries, timeouts, fallbacks, virtual keys, budgets, caching, Langfuse callbacks, health | [litellm-proxy.md](litellm-proxy.md) |

## Assets and copy targets

| Asset | Copy to | Depends on |
| --- | --- | --- |
| [litellm_config.yaml.template](../assets/litellm_config.yaml.template) | `gateway/litellm_config.yaml` | pinned LiteLLM proxy |
| [compose.gateway.yaml.template](../assets/compose.gateway.yaml.template) | `gateway/compose.gateway.yaml` | Docker Compose, pinned images |
| [gateway_client.py.template](../assets/gateway_client.py.template) | `chat/infrastructure/gateway.py` | stdlib |
| [check_gateway_config.py](../assets/check_gateway_config.py) | `tools/check_gateway_config.py` or run in place | stdlib |

```text
python -c "import json,sys,yaml; json.dump(yaml.safe_load(sys.stdin), sys.stdout)" \
  < gateway/litellm_config.yaml | python check_gateway_config.py --production chat-default -
docker compose -f gateway/compose.gateway.yaml config --format json \
  | python check_gateway_config.py -
```

The checker reads JSON only; the conversion step needs PyYAML or an
equivalent converter in the consumer. Exit codes: 0 clean, 1 findings, 2
invalid input. Findings never print configuration values.

### Migration and wiring

Move copied `llm/gateway_settings.py` to `chat/infrastructure/gateway.py` and
update imports in the composition root only. Keep the `LLM_GATEWAY_` environment
prefix: `URL`, `KEY`, `ALIAS`, `TIMEOUT_SECONDS` remain compatible.
`URL` may be a gateway root or end in `/v1`; the loader produces exactly one
`/v1`, including behind a path prefix. Queries (even empty `?`), fragments,
userinfo, whitespace, invalid ports and repeated `/v1` are errors.
Do not trim malformed URLs to make them valid.

Construct the OpenAI SDK client once from `openai_client_kwargs()` and inject
its `chat.completions.create` into the existing `AzureOpenAIChatClient` from
`kit-llm-client`. That compatibility name does not impose an Azure URL on the
injected operation. The direct Azure factory remains separate. Application
services depend only on `chat.core.ChatClient`; lifespan owns SDK cleanup.
The proxy is operator-owned, not an automatic service or in-process LiteLLM
dependency. No client or credential is created at module import.

## Verification

- Run the checker on the configuration and the resolved compose images in CI.
- Start the stack locally, probe `/health/liveliness` and
  `/health/readiness`, then send one request per alias with a test virtual
  key and confirm the served model, cost record and trace metadata.
- Induce a deployment error, such as an exhausted quota, in a non-production
  environment to confirm the fallback path; confirm a budget-exhausted key is rejected.
- Run the evaluation suite (`kit-llm-evaluation`) for every alias after a
  model, fallback or gateway version change.

## Limits

The toolkit tests parse the templates and run the checker and the settings
loader offline. They do not start the proxy, Redis or Postgres, pull
images, contact Azure, or verify budgets, fallbacks or traces at runtime.
Environment references are checked for syntax, not resolved; the operator
must validate their actual endpoint, credential, model and parameter support.
Do not deploy the optional partner routes until the existing pinned image
passes the qualification in [litellm-proxy.md](litellm-proxy.md).
