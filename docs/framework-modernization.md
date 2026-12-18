# Python framework modernization

This reference records the framework decisions, boundaries and verification
contracts for the FastAPI and Django choices in the Copier starter and the
portable backend and AI capabilities. Commands live in the
[command matrix](../PROJECT.md#commands); generated deployment steps live in
the [starter deployment guide](../packages/starter/DEPLOYMENT.md).

## Scope and acceptance

FastAPI and Django are distinct framework choices (`framework` in
[copier.yml](../copier.yml)). Django projects use Django's own settings, apps,
ORM, migrations, authentication, middleware and test facilities rather than a
FastAPI-shaped runtime. DRF is added only for a demonstrated REST API
requirement.

Acceptance is observable behavior, not the presence of a directory or a
configuration file. Unsupported combinations fail with actionable errors: Redis
rate limiting, Entra bearer validation and the text generator require
`framework=fastapi`. Generated documentation does not imply that cloud
resources, native agents or optional services were tested because a template
rendered.

## Architecture decisions

### Chat interfaces and Azure model providers

Three concepts stay separate:

1. **Model:** an LLM is the underlying model technology. The term remains
   appropriate in evaluation, model governance, error taxonomies and LLMOps.
2. **Interface:** `ChatClient` describes a stateless message-based inference
   contract, including system and user messages. It can perform extraction or
   classification without being a conversational product.
3. **Product:** conversation history, authorization, retention, user experience
   and tool execution belong to application features, not the SDK wrapper.

`chat` names the message-based capability; it is not a blanket replacement for
every `llm` identifier. Published imports, telemetry names, environment
variables and APM skill identities stay stable unless an actual contract
change requires migration. `Protocol` and structural checks identify ports;
filenames and class suffixes do not enforce architecture.

The runtime supports two modes:

- **Direct Azure OpenAI v1:** the deployment exposes `/openai/v1/`; Chat
  Completions is the kit contract. Responses is a different API, not a rename
  of `complete`.
- **Gateway:** `gateway/<job-alias>` calls an explicitly configured
  LiteLLM-compatible `/v1` endpoint with a virtual key. Gateway keys, aliases
  and URLs are operator inputs, not Azure deployment names or managed-identity
  settings. The application addresses a job-named alias and does not branch on
  model vendors.

Provider SDK imports, including OpenAI, LiteLLM, Anthropic and Mistral SDKs,
stay outside Core and Application; the inward-import regression also rejects
unlisted provider SDKs. `AzureOpenAITextGenerator` remains a compatibility
alias in the runtime. Portable gateway settings copy to
`chat/infrastructure/gateway.py` with the `LLM_GATEWAY_` environment prefix,
and Pydantic-specific structured-output handling belongs in
`chat/infrastructure`; see the
[client guide](../packages/ai/.apm/skills/kit-llm-client/references/guide.md).

Azure hosting does not imply a single wire protocol:

- **Claude on Foundry** uses `/anthropic/v1/messages` with a top-level
  `system` field. LiteLLM's `azure_ai/claude-*` route translates
  chat-completions input; `azure/` is not the Claude route. Keep the `claude`
  identity visible in the upstream deployment selector. A model selector never
  rewrites Claude or a gateway URL to `/openai/v1/`.
- **Mistral on Azure** uses the deployment's actual endpoint and the LiteLLM
  Azure AI route, not the direct-vendor `mistral/` route.
- **Authentication:** a gateway virtual key authenticates the application to
  LiteLLM; upstream keys, Entra audiences, RBAC and refresh are configured
  independently. Microsoft documents the `https://ai.azure.com/.default`
  audience for Claude.
- **Capabilities:** system and developer messages, reasoning controls,
  schemas, tools and sampling parameters vary by model. Unsupported options
  fail explicitly; instructions and security constraints are never dropped.
- **Data terms:** Foundry availability and Azure billing do not prove
  identical hosting, residency, retention or content filtering. Check the
  provider, model version, deployment type and region before routing sensitive
  data or configuring fallback.

LiteLLM stays in the optional gateway package. Generated applications do not
install it, and no direct Anthropic SDK implementation exists. The portable
Compose asset requires an operator-supplied tag-and-digest image through
`LITELLM_IMAGE`. Client wire tests and static gateway checks do not establish
live translation, provider access, region availability or model quality.

### Keep the framework boundary explicit

The maintainer library, portable capability packages, application runtime,
delivery assets and Copier starter have different owners; see
[package kinds](../packages/README.md) and [ownership](../OWNERSHIP.md).
Django is not installed into the FastAPI runtime to make the starters
symmetrical.

For Django, app boundaries follow business capabilities. Native models,
querysets, managers, forms, migrations and admin are legitimate framework
components. Extract use-case services for real multi-step workflows; do not
add a repository interface around every ORM operation.

For FastAPI, keep explicit composition, dependencies, lifespan and typed
request/response boundaries. Persistence and external-service adapters do not
own routing or depend on presentation. Shared wire conventions do not require
shared middleware implementations.

### Versions, naming and directory layout

Generated applications declare `django>=5.2.19,<5.3`, the Django 5.2 LTS
series, with their own committed lock. The maintainer environment pins Django
5.2.20 and pytest-django so the starter's Django code executes in the same
series. Generated applications track one LTS series; Copier offers no series
choice.

The toolkit's Python 3.13/3.14 CI matrix is authoritative. A dependency's
declared support for another Python version is not an executed matrix. Keep
OpenTelemetry API, SDK and instrumentation versions mutually compatible.

Use a hyphenated repository and distribution slug and valid Python identifiers
for import packages. The starter's `src/app` package is the entry-point
contract. A Django feature can have native `apps.py`, `models.py`,
`migrations/`, `views.py`, `urls.py`, tests and, when needed, `admin.py`,
`forms.py` and `templates/<feature>/`. App labels and migration histories are
persistent identifiers, not cosmetic names.

FastAPI features use routers, request/response models, dependencies, use-case
services and selected persistence adapters. A small service does not need an
empty domain/application/infrastructure folder per feature.

### DRF is optional, not a second framework default

Plain Django is sufficient for the generated health application,
server-rendered forms and many small endpoints. Add DRF when a consumer needs
its serializers, parsers and renderers, generic views, viewsets or browsable
API.

| Concern | Django/DRF decision |
| --- | --- |
| Validation | Use forms/model validation or explicit Django boundary validation; with DRF, serializers own wire validation. A return annotation alone does not create a response schema. |
| Routing | Keep native URLconf; use DRF routers only when their resource/viewset conventions fit. |
| Permissions | Choose explicit defaults. DRF defaults to AllowAny; object checks do not filter list querysets or authorize object creation. |
| Pagination | Select a paginator and bounded page size; never return an unbounded queryset. |
| Schema/client generation | Prefer a reviewed drf-spectacular integration over DRF's deprecated built-in schema generator; validate the emitted OpenAPI before generating a client. |
| Session authentication | Keep Django sessions and CSRF; enforce CSRF on login as well as authenticated unsafe requests. |
| Tokens | Use an explicit validated token contract. DRF's simple token scheme is not a rotating, expiring OAuth implementation. |
| Throttling | Cache-backed DRF throttles are approximate and race-prone; they are neither authorization nor DDoS protection. |

The starter generates no DRF, admin, browser-login, Redis, paid AI endpoint or
ASGI serving contract for Django.

### Browser and deployment contracts

Prefer a same-origin browser/API topology with a development proxy and an
explicitly configured production route. A development proxy does not deploy
production routing. CORS is not authentication or CSRF protection.
Cookie-authenticated unsafe requests require CSRF defenses; bearer-token APIs
never acquire a cookie fallback.

Request-size enforcement, application throttling and edge abuse protection
solve different problems. Document the limit, enforcement location, response
shape and distributed behavior.

Production containers do not use reload servers, source bind mounts or
development credentials. Migration and static collection have an explicit
owner rather than running in every web replica. Azure readiness also requires
identity, secrets, networking, persistent data, trusted proxy configuration
and observed probes.

| Boundary | FastAPI | Django |
| --- | --- | --- |
| Request context | Pure ASGI/contextvars; restore the prior value and distinguish child-task inheritance from request lifetime | Native middleware with explicit context cleanup; no BaseHTTPMiddleware transplant. |
| Errors | RFC 9457 handlers and outer runtime boundary | Native exception/CSRF handlers and method responses; test `DEBUG=false` behavior. |
| Body size | Declared-size rejection plus counting bytes read through the ASGI receive wrapper | Django memory/upload thresholds are not a raw-body limit; state the WSGI/proxy enforcement contract. |
| Rate keys | Route authentication dependencies run after the middleware limiter; principal quotas require earlier authentication | Configure DRF/user/cache behavior explicitly; shared replicas need a shared store. |
| CORS | Caller-owned composition; inner CORS misses generic outer 500 responses | Same-origin needs no CORS package; add reviewed django-cors-headers only for a real cross-origin requirement. |
| HTTPS/proxies | Restrict trusted forwarded peers and prevent direct proxy bypass | Set `SECURE_PROXY_SSL_HEADER` only when the trusted proxy strips and sets the header. |
| Cookies | Explicit session boundary; no fallback from bearer headers to cookies | Native Secure/HttpOnly/SameSite policy; SameSite does not replace CSRF. |
| Static assets | Separate build/static host or explicitly configured server | `collectstatic` when staticfiles is selected, then an explicit static server, not `runserver`. |
| Shutdown | Lifespan owns pools, credentials, exporters and cancellation | Native process/database lifecycle; no migration in web-worker startup. |

Check headers on success, handled failures, unexpected errors and preflight.
Set a product-specific Content Security Policy, referrer policy and embedding
policy. Do not enable HSTS preload or broad credentialed CORS by copying an
unrelated example.

The SPA's runtime configuration is public. `identity=true` emits MSAL browser
code when React is selected. Browser sign-in does not implement Django API
token validation. Production SPA hosting and `/api` routing are an explicit
deployment decision, separate from Vite's local proxy and from API-only
Container Apps delivery.

### Azure, migrations and host automation

The generated deployment contract is Azure Container Apps. App Service is a
viable alternative only for a separately specified workload.

Liveness is dependency-free. Readiness checks selected dependencies within a
timeout budget that fits the platform probe, including connection, credential
and query work. Validate the probe Host and HTTPS-redirect behavior on the real
ingress path.

Schema-changing releases need an isolated migration execution with a migration
identity, serialization, a deadline and a failure gate before traffic
promotion; the web runtime identity does not own schema DDL. The generated
pipeline neither creates nor runs a migration job and is a single-revision
deployment, not an expand/migrate/contract rollout. See the
[starter deployment guide](../packages/starter/DEPLOYMENT.md).

Ansible is not part of the managed-container workflow: Compose owns the local
service topology, Docker owns images, Bicep or Terraform own Azure resources
and the pipeline owns application delivery. Workstation provisioning is a
separate operator concern. Copier's `jinja2-ansible-filters` dependency is a
template-filter library, not an Ansible capability, and its dependency and
license records stay accurate.

Kubernetes, Helm and AKS are outside the supported setup. Application code
depends only on OCI images and the health and configuration contracts.

### Agentic development

Extend existing capability owners and select only what the consumer needs.
Root policy stays small, language and framework invariants are path-scoped and
detailed procedures load on demand. Django work uses the existing backend,
test and review roles with Django-specific guidance.

MCP documentation lookup is optional and untrusted input. A manifest does not
prove authentication, native discovery or least-privilege enforcement. AI
application features are opt-in: bounded jobs, explicit tool authorization,
content-free telemetry, cancellation and evaluations take precedence over
another agent framework.

Augment Code is a separate host-adoption decision. Its
[skill documentation](https://docs.augmentcode.com/cosmos/config-skills)
describes discovery from project `.agents/skills` and `.claude/skills` with
organization and user precedence, and its
[MCP documentation](https://docs.augmentcode.com/cosmos/config-mcp) separates
connection access from secret access. Neither certifies this kit's roles,
hooks, permissions or APM projections in Augment. The kit adds no duplicate
portable sources and starts no Augment MCP servers.

### Choosing a consumer layout

The `src/app` package is the generated composition root.

| Concern | Django consumer | FastAPI consumer |
| --- | --- | --- |
| Composition | Native settings, URLconf and WSGI; `AppConfig` for selected apps | App factory, routers, dependencies and lifespan |
| Feature ownership | A native app per business capability, not per database table | A feature's router, boundary schemas and use cases |
| Persistence | Models, querysets/managers and app-owned migrations | Selected adapters and consumer-owned Alembic migrations |
| Business logic | Model methods for local invariants; explicit services for multi-step workflows | Pure rules/use cases with injected infrastructure where needed |
| HTTP validation | Forms or explicit Django validation; serializers when DRF is selected | Pydantic request/response models |
| Browser authentication | Native sessions and CSRF for same-origin browser workflows | Deliberately selected bearer or BFF/session boundary |
| Shared identifiers | Preserve app labels, table names and migration dependencies | Preserve published paths, schemas and database identifiers |

Do not move migrations, rename app labels or substitute ORM implementations as
a cosmetic refactor. Tests follow feature ownership; contract and integration
tests exercise the real framework composition.

For a Django REST feature, decide the caller and authentication model first,
then add DRF through the consumer's reviewed manifest and lock. Configure
permissions, queryset filtering, object/create authorization, parser limits,
pagination and schema generation together, and test a denied request and a
bounded list before generating a frontend client.

### Comment and lint scope

Comments explain non-obvious intent, contracts or constraints; they do not
repeat the code. Sentence conventions apply to prose, not to executable
directives or each physical line of a wrapped paragraph.

The PR template's `markdownlint-configure-file` override sets MD041 to level 2
because the template body sits below GitHub's PR title. Other Markdown checks
stay enabled for the template.

## Enforced contracts

| Contract | Owner |
| --- | --- |
| LLM policies bound the whole operation, including capacity waits and retries, with a cooperative deadline; nonfinite timeouts and zero capacity are rejected. Blocking provider code can still overrun a cooperative deadline. | [LLM client assets](../packages/ai/.apm/skills/kit-llm-client/assets/core.py.template) |
| Django settings reject trailing-dot `ALLOWED_HOSTS` entries; Django strips the trailing dot from request hosts, so such entries never match. | Starter and [portable Django settings](../packages/backend/.apm/skills/kit-django-service/assets/environment.py.template) |
| Generated IaC preflight rejects literal credential values, including `APP_SECRET_KEY`. | Starter `scripts/validate_environment.py` |
| Generated Python API projects run `ty check` through the `typecheck` task. | Starter `Taskfile.yml` |
| The Container Apps identity selector (`AZURE_CLIENT_ID`) is independent of telemetry. | Starter Bicep and Terraform |
| Deployment smoke checks require an observed 2xx response; redirects are not readiness. | [Delivery package](../packages/delivery/README.md) |
| Instructions stay within 2,500 characters and 20 lines each, and 12,000 modeled characters per path. | [Context budget test](../tests/guards/test_context_budget.py) |

## Migration and rollback walkthrough

1. Preserve existing consumer edits, answers and locks. Inventory the actual
   framework, database schema, selected APM profile, secrets, native hosts and
   deployment resources.
2. Use a reviewed published template revision. Generate a disposable
   comparison or use Copier's update workflow on a clean consumer branch;
   resolve conflicts without overwriting consumer-owned files. Change answers
   through Copier's input options, not by editing the answers file. Review
   template tasks, migrations and extensions before granting trust; do not add
   `--trust` to a template that does not require it.
3. Review and audit the application lock before installation. Django LTS
   support, DRF compatibility and OpenTelemetry compatibility are separate
   checks. When an update changes the development manifest, refresh and audit
   the consumer lock before running locked commands; a preserved lock does not
   prove it resolves a changed manifest.
4. Review generated Task, CI and APM policy changes together. Exact profile
   pins and the permitted dependency closure must agree; an APM `*` matches one
   path segment only.
5. Run unit and framework request tests, then generated contract and build
   checks. Test optional integrations with isolated fakes before disposable
   database, image and browser checks.
6. Run native deployment checks with real production settings without leaking
   values: TLS, host/proxy trust, secret references, RBAC, private DNS, data
   privileges, probe budgets, telemetry and alert delivery.
7. Back up and rehearse compatible data migration separately. Deploy only after
   migration/traffic ordering and the previous image's schema compatibility are
   established.
8. Roll back application, configuration and profile revisions together with
   their locks when safe. A code rollback does not undo destructive schema
   changes, data writes, resource deletions or user sessions; retain the
   previous schema until the rollback window closes.

Copier update correctness between published tags, hosted protection rules and
real data rollback are operator qualification tasks; repository rendering
tests do not establish them.

## Production sign-off

Before promoting a generated application, record evidence for each applicable
item, with a named owner and rollback decision:

- Build and start the locked Linux image; verify non-root/read-only operation,
  process shutdown, resource limits and dependency startup failures.
- Exercise browser login/logout, CSRF rotation, cookies, preflight, headers and
  production SPA/API routing in the intended browser and HTTPS topology.
- Test direct-origin bypass, forged forwarded headers, raw/chunked upload
  limits and shared quota-store failure under the real ingress configuration.
- Measure Django PostgreSQL readiness end to end, including token acquisition,
  DNS, connect and query work, against the platform probe budget.
- Rehearse migration identity and default privileges, serialization,
  backup/restore, static/media serving where selected and schema-compatible
  rollback.
- Observe Azure private networking, identity authorization, secret rotation,
  probe behavior, telemetry and alert delivery.
- Qualify the published APM and template revisions, native host discovery and
  permissions, MCP access and removal, and model-backed evaluations separately.

## Grounding

Primary framework, browser, container, Azure, Copier and APM sources are in
the [source register](sources.md). Recommendations are evaluated against the
existing architecture, not adopted as a blanket upgrade. The pinned APM CLI
(`apm-cli==0.39.4` in [pyproject.toml](../pyproject.toml)) and its tests are
the compatibility authority for this checkout.

## Verification contract

Use the [command matrix](../PROJECT.md#commands) and
[test tiers](../tests/README.md). Audit owned APM output before regeneration
and preserve a failing test's original output before retrying.

Report separately:

1. Source/schema and rendering checks.
2. Executed framework request and integration tests.
3. Installed-package and real APM delivery checks.
4. Container, database and browser checks in their actual runtime.
5. Named native-agent/model and hosted Azure checks.

Claim only the levels actually executed. See [compatibility](compatibility.md),
[agentic development](agentic-development-review.md) and
[platform integration](platform-implementation.md) for limitations.
