# Python framework modernization

Review started 2026-11-24. This document records the implementation plan,
framework decisions and qualification boundaries. Existing uncommitted changes
are the review baseline, not work to discard or reproduce.

Full verification is **not green**. The [coordinated follow-up](#coordinated-follow-up-qualification)
records the latest bounded fixes, independent review and unresolved execution
failures separately from the earlier implementation results.

## Scope and acceptance

Support FastAPI and Django as distinct framework choices in the existing
Copier/APM workflow. Prefer Django's own settings, apps, ORM, migrations,
authentication, middleware and test facilities rather than wrapping them in a
FastAPI-shaped runtime. Add DRF only for a demonstrated REST API requirement.

The review covers:

- Framework selection, package names, project/app layout and dependency direction.
- Copier inputs, generated tasks, dependency locks and update compatibility.
- API contracts, browser clients, development proxies and production routing.
- Authentication, authorization, CSRF, CORS, cookies, headers and proxy trust.
- Request limits, rate limits, correlation, errors and streaming lifecycles.
- Containers, overrides, migrations, static files, probes and Azure integration.
- Optional Ansible configuration management and its operator boundary.
- APM ownership, profile selection, agent instructions, MCP trust and evaluations.
- Regression tests, existing behavior, migration/rollback and readiness evidence.

Acceptance is observable behavior, not the presence of a directory or a
configuration file. Unsupported combinations must fail with actionable errors;
generated documentation must not imply that cloud resources, native agents or
optional services were tested merely because a template rendered.

## Ordered plan

| Phase | Owner | Acceptance |
| --- | --- | --- |
| Inventory | Planner and runtime researcher | Map existing support and concrete gaps to owning files and tests; preserve the current tree. |
| Grounding | Documentation researcher | Check primary framework, browser, container, Azure, Ansible, Copier and APM documentation; distinguish recommendations from pinned-version behavior. |
| Regression | Test author | Reproduce each selected behavior defect before implementation, including a negative or boundary case. |
| Implementation | Bounded framework/runtime workers | Correct the owning source and directly dependent callers; no duplicate scaffolding engine or new universal framework abstraction. |
| Integration | Coordinator | Check generated combinations, native conventions and existing FastAPI behavior; update the actual user-facing workflow. |
| Qualification | Coordinator and read-only reviewer | Run focused checks, the full repository gate and APM smoke as applicable; report failures, skips and live checks separately. |

Implementation follows inventory and grounding. Independent changes may proceed
in parallel only with disjoint write sets. Dependency changes require the
repository's lock, audit and installation sequence. Cloud provisioning, remote
publication, global agent configuration and destructive data migration are not
part of an automatic cleanup.

## Inventory and work packages

Django support was already present at the start of this review. The important
gap was qualification and consistency, not another scaffolding engine.

| Surface | Existing support | Work or qualification needed |
| --- | --- | --- |
| Copier | Explicit FastAPI/Django selection; optional PostgreSQL, React, Azure IaC and CI provider | Execute Django tests rather than skip them; retain fail-closed unsupported combinations. |
| Django | Native settings, AppConfig, URLs, WSGI, management entry point, health and tests | Isolate tests, sanitize logging, validate configuration, exercise production request behavior and document deployment budgets. |
| FastAPI runtime | ASGI middleware, problems, readiness, optional identity/database/rate limiting/telemetry | Reproduce long decimal Content-Length and failed-rollback defects; clarify middleware composition limits. |
| APM | Existing backend bundle already contains both framework capabilities | Dispatch procedures by framework and restrict generated policy to the selected pinned closure. |
| React | Vite/Bun scaffold and development API/health proxies | Include selected frontend validation in local and hosted CI; test Django selections. |
| Containers | Locked multistage image, non-root user, read-only filesystem and local override | Retain these protections; distinguish rendered Compose from an executed production image. |
| Azure | Container Apps, ACR, optional PostgreSQL/telemetry, Bicep/Terraform and two CI systems | Qualify network/identity/probes; do not imply a generated migration job or live deployment. |
| Ansible | No managed-host deployment; Copier has an Ansible-filter dependency | Keep host configuration management an explicit, separate choice, not a hidden application dependency. |
| Kubernetes | Previously included gateway manifests and deployment guidance in portable IaC skills | Remove current enablement; retain OCI/health/configuration boundaries for a future explicit extension. |
| Comments and lint | Canonical Python conventions, portable checker, native pragmas | Align prose rules without corrupting directives, wrapped paragraphs or identifiers. |

The implementation lanes are:

1. Add audited Django 5.2 LTS and pytest-django to the **maintainer development**
   environment; do not change the FastAPI runtime's framework dependency.
2. Retain failing tests for the two runtime defects, fix them locally and
   correct the associated documentation claims.
3. Exercise generated Django behavior with real Django request handling and
   synthetic external services. Correct the starter and portable examples at
   their respective owners.
4. Align framework instructions, middleware/API/rate-limit procedures and
   native Django layout/migration/DRF guidance.
5. Include the selected SPA in completion and CI gates without adding a web
   dependency to backend-only projects.
6. Test consumer APM authorization against the pinned CLI, including permitted
   selected dependencies and rejected unselected packages/MCP servers.
7. Resolve comment-policy inconsistencies, run integrated verification, then
   obtain an independent read-only diff review.
8. Remove Kubernetes/AKS/Helm deployment materials from the current packages.
   Preserve protective warnings, not operational cluster recipes or hidden
   selectable defaults.

## Architecture decisions

### Follow-up: chat interfaces and Azure model providers

The follow-up review separates three concepts that must not be conflated:

1. **Model:** an LLM is the underlying model technology. The term remains
   appropriate in evaluation, model governance, error taxonomies and LLMOps.
2. **Interface:** `ChatClient` describes a stateless message-based inference
   contract, including system/user messages. It can perform extraction or
   classification without being a conversational product.
3. **Product:** conversation history, authorization, retention, user experience
   and tool execution belong to application features, not the SDK wrapper.

Use `chat` for the message-based capability, not a blanket replacement of every
`llm` identifier. Preserve published imports, telemetry names, environment
variables and APM skill identities unless an actual contract change requires
migration. A system prompt is not evidence that all models support identical
roles, structured output, token parameters or tools.

The reference worktree reinforces message-based `chat` naming, but its
implementation and guidance are not a provider-portability specification:
it still uses a `Port`-suffixed interface and an Azure-specific LiteLLM route.
Copy the useful dependency direction, not contradictory naming rules or
hard-coded provider assumptions. In this kit, `Protocol` and structural
checks identify ports; filenames and class suffixes do not enforce architecture.

The selected implementation keeps:

- Existing direct Azure OpenAI v1 behavior and public `TextGenerator` imports.
- A separate explicit `gateway/<alias>` mode for a reviewed LiteLLM-compatible
  `/v1` endpoint. Gateway virtual keys, aliases and URLs are operator inputs;
  they are not Azure deployment names or managed-identity settings.
- LiteLLM in its existing optional gateway package for provider translation,
  routing and centralized policy. No new runtime dependency or automatically
  deployed proxy is necessary for client compatibility.
- All provider SDK imports outside Core/Application, including but not limited
  to OpenAI, LiteLLM, Anthropic and Mistral SDKs. Existing advisory hooks remain
  advisory; mandatory gates own failures.

Provider names below are non-exhaustive examples, not a supported-vendor
allowlist. The application addresses a job-named gateway alias and does not
branch on model vendors. Additional Azure-hosted models use reviewed LiteLLM
route configuration and evaluations rather than application-code changes when
they implement the same chat contract. A new protocol or unsupported capability
still needs an explicit integration; Azure hosting alone never proves support.

All providers being hosted in Azure does **not** imply a single wire protocol.
Claude on Foundry is not an Azure OpenAI chat-completions deployment. The
gateway's upstream route, endpoint, credential scope and model capabilities
must match its actual provider. A model selector must never silently rewrite
Claude or a gateway URL to `/openai/v1/`.

The provider review established these illustrative distinctions:

- **Azure OpenAI v1:** the deployment exposes `/openai/v1/`; Chat Completions
  is the existing kit contract. Responses is a different API, not a cosmetic
  rename of `complete`. A supported SDK/API does not imply every deployment
  supports both operations.
- **Claude on Foundry:** the documented endpoint is
  `/anthropic/v1/messages`. System instructions occupy the native top-level
  `system` field. LiteLLM's `azure_ai/claude-*` route performs the translation
  from chat-completions-shaped input; `azure/` is not the Claude route.
  The inspected LiteLLM implementation detects Claude from the deployment
  selector, so do not hide its `claude` identity inside an arbitrary upstream
  deployment name. Clients may still use job-named gateway aliases.
- **Mistral on Azure:** use the Azure deployment's actual endpoint and the
  corresponding LiteLLM Azure AI route, not the direct-vendor `mistral/`
  route. A model's catalog category of `chat-completion` alone does not prove
  support for every OpenAI parameter or every Foundry endpoint family.
- **Authentication:** a gateway virtual key authenticates the application to
  LiteLLM; it is not the upstream Azure credential. Upstream keys, Entra
  audiences, RBAC and refresh behavior are independently configured.
  Microsoft documents the `https://ai.azure.com/.default` audience for Claude;
  the Azure OpenAI token-refresh switch is not proof of Claude refresh support.
- **Capabilities:** system/developer messages, reasoning controls, schemas,
  tools and sampling parameters vary by model. Preserve the supported common
  contract, fail explicitly on unsupported options, and evaluate changes.
  Never silently drop instructions or security-relevant constraints.
- **Data terms:** availability through Foundry and Azure billing do not prove
  identical hosting, residency, retention or content-filtering terms. Check
  the exact provider, model version, deployment type and region before routing
  sensitive data or configuring fallback.

LiteLLM is useful here because actual provider protocols differ, not because
every application needs another framework. Its SDK and proxy are separate
deployment choices. This change reuses the existing proxy capability and
OpenAI-compatible client transport; it does not install LiteLLM into every
generated application or add a direct Anthropic SDK implementation.
The portable Compose asset requires an operator-supplied tag-and-digest image
through `LITELLM_IMAGE`; it does not select a concrete LiteLLM release. Research
against a source tag therefore cannot qualify an unspecified deployed image.

The portable copy targets now place gateway settings at
`chat/infrastructure/gateway.py` while preserving the `LLM_GATEWAY_` environment
prefix. Pydantic-specific structured-output handling also belongs in
`chat/infrastructure`, not the dependency-free application layer. Existing
consumer copies must move that helper and update its imports as documented in
the [client migration guide](../packages/ai/.apm/skills/kit-llm-client/references/guide.md).
The generic inward-import regression rejects unlisted provider SDKs as well as
the illustrative named vendors.

Acceptance for this follow-up:

1. Preserve direct Azure requests and embedding behavior.
2. Exercise gateway URL/alias/token-cap handling through the released SDK and
   an offline HTTP transport; reject conflicting auth and API-version settings.
3. Keep strict response/usage validation, private diagnostics, bounded deadlines
   and unchanged caller cancellation.
4. Align copied gateway paths, configuration examples, provider checks and
   generated starter settings. Do not emit an unrequested proxy deployment.
5. Run negative SDK-boundary tests and existing hook/Protocol regressions.
6. Keep native Windows workstation provisioning separate and omit Ansible from
   the current managed-container workflow.

Client wire tests and static gateway configuration checks are distinct from
live LiteLLM-to-Azure translation and model-quality evaluations. Neither can
establish provider access, region availability, contractual terms or production
readiness without the target deployment.

#### Follow-up implementation and verification

The runtime and generated FastAPI service now support the explicit gateway
mode. Direct Azure and embedding contracts remain unchanged. Gateway and
upstream credentials are separate; application code does not select vendors
from a fixed registry. No dependency, proxy deployment, workstation setup or
Kubernetes capability was added.

The independent read-only review found three issues, all resolved:

1. Direct tracing-adapter construction could override a gateway virtual key
   with a token provider. The factory and adapter now share Core authentication
   validation, before SDK loading or client creation respectively.
2. Renaming the documented adapter broke existing tracing imports. The
   historical `AzureOpenAITextGenerator` name remains a compatibility alias;
   its regression constructs the client and generates a synthetic response.
3. Portable guidance incorrectly applied the direct-mode URL restriction to
   gateway mode. It now distinguishes both contracts without introducing a
   cross-package resource dependency.

The review-fix regression first produced **3 failures and 4 passes**. The final
runtime/embedding/tracing and repaired-contract selection passed **583 tests**:

```powershell
$checks = @(
  'tests\unit\runtime\test_ai.py'
  'tests\unit\runtime\test_validation.py'
  'tests\integration\runtime\test_ai_sdk.py'
  'tests\integration\runtime\test_ai.py'
  'tests\unit\runtime\test_ai_layers.py'
  'tests\unit\runtime\test_retrieval_embeddings.py'
  'tests\unit\runtime\test_retrieval_models.py'
  'tests\unit\runtime\test_retrieval_layers.py'
  'tests\unit\runtime\test_telemetry.py'
  'tests\integration\starter\test_service.py::test_api_generated_project_passes_its_own_checks_offline'
  'tests\unit\repo_guards\test_edge_refresh_resources.py::test_envoy_template_parses_with_resilience_settings'
  'tests\unit\repo_guards\test_edge_refresh_resources.py::test_traefik_template_balances_and_limits_per_client'
)
uv run --locked --no-sync --offline pytest @checks -n 0 --no-cov -q --tb=short
```

The final generated gateway and direct-Entra lifecycle rerun passed
**19 tests**, with 74 unrelated cases deselected:

```powershell
uv run --locked --no-sync --offline pytest tests\integration\starter\test_services.py `
  -k 'generated_gateway or generated_ai' -n 0 --no-cov -q --tb=short
```

The combined portable resources, SDK import boundaries, instruction scopes,
existing edit hooks and Protocol checks passed **542 tests**. AI instructions
now discover exact `chat.py` and `ai.py` modules as well as chat packages,
without increasing context budgets. The generic portable import guard exposed
and prevented the Pydantic application-layer dependency described above.

Gateway telemetry also has a retained red/green regression. It identifies the
instrumented `openai` protocol rather than incorrectly claiming a direct Azure
route or guessing the upstream model vendor. Direct telemetry values remain
unchanged.

Qualification is **not fully green**:

- `task verify` passed the lock check and all **17 static gates**, then reached
  its **4,500-second** test-session limit: **8,640 passed, 3 failed, 26 skipped
  and 7 errors**. The three stale assertions omitted the generated type-check
  task or expected `/readyz` instead of the existing `/health/ready` contract;
  their exact replacements passed in the 583-test selection. The seven errors
  shared a **180-second Copier fixture timeout**. A separate update/replay
  retry also timed out. Neither a complete suite nor current branch coverage
  is certified by that interrupted run.
- A later `task verify -- static` encountered concurrent, unrelated workload
  tooling changes in formatting, lint and types. Its conventions check also
  identified this change's facade docstring listing a delegated exception;
  that docstring was corrected to follow the repository's direct-raise rule.
  Final scoped Ruff, formatting, types and runtime convention checks passed.
  Concurrent files were preserved, not edited to obtain a green result.
- `task verify -- source` and `task verify -- docs` passed before the final
  report wording edits. Post-edit reruns both waited the full **1,800-second**
  shared workload limit and exited before running their gates; no lock was
  bypassed. The pinned Markdown gate still reports repository-wide findings;
  changed lines in all 17 Markdown files owned by this follow-up were checked
  against the preserved request baseline with no findings. No rule was
  disabled or unrelated document reformatted by this follow-up.
- The portable implementation review reported 13 pre-existing full-Ruff
  style/complexity diagnostics in the Azure adapter's parsing/error bodies.
  Those were not waived or represented as a clean unrestricted lint result;
  no unrelated error-handling refactor was made to remove them.
- `task apm:smoke` passed source validation and policy status, but the first
  native Copilot install exceeded the unchanged **120-second** deadline.
  This is not a complete native/profile smoke pass.
- The narrower existing APM runner passed install, compile, content/provenance
  checks, all **31 audit checks**, frozen install and frozen provenance for
  `kit-llm-client`, `kit-llm-gateway` and their required `kit-python-service`
  resource owner, with the same default deadline. The initial two-skill
  selection correctly rejected the missing Python reference owner; it was
  added explicitly rather than weakening resource closure.

The scoped APM invocation reused the existing launcher, source validation and
environment policy:

```powershell
@'
import os
import sys
from scripts import apm_smoke

apm = apm_smoke._smoke_apm_executable()
if apm is None or not apm_smoke._source_is_valid():
    raise SystemExit(1)
env = {key: value for key, value in os.environ.items()
       if not key.startswith("GIT_CONFIG_")}
env.update(apm_smoke.apm_module.APM_ENVIRONMENT_FLAGS)
env["APM_E2E_TESTS"] = "1"
sys.exit(apm_smoke.smoke_profile(
    "ai", (), apm=apm, env=env,
    session_skills=("kit-llm-client", "kit-llm-gateway", "kit-python-service"),
))
'@ | uv run --locked --no-sync --offline python -
```

The scoped smoke is packaging evidence, not native IDE execution or remote
release resolution. Docker's Linux engine was unavailable, and no concrete
LiteLLM image or Azure deployment was supplied. Live translation, authentication
renewal, provider capabilities, data terms and model quality still require
operator qualification. Re-run the complete suite and full APM smoke on a
controlled host before release; do not raise deadlines or relax assertions to
turn these observations into a production-readiness claim.

### Keep the framework boundary explicit

The maintainer library, portable capability packages, application runtime,
delivery assets and Copier starter have different owners; see
[package kinds](../packages/README.md) and [ownership](../OWNERSHIP.md).
Do not install Django into the FastAPI runtime merely to make the two starters
look symmetrical.

For Django, app boundaries should follow business capabilities. Native models,
querysets, managers, forms, migrations and admin remain legitimate framework
components. Extract use-case services for real multi-step business workflows;
do not add a repository interface around every ORM operation. Keep pure domain
rules independent where that separation earns its cost.

For FastAPI, retain explicit composition, dependencies, lifespan and typed
request/response boundaries. Persistence and external-service adapters should
not own routing or depend on presentation. Shared wire conventions do not
require shared middleware implementations.

### Versions, naming and directory layout

Generated applications keep the Django 5.2 LTS series with a minimum patch of
5.2.19, the reviewed November 2026 security release; they use a bounded series
range and their own committed lock. Django 5.2 remains in extended security
support through April 2028. The maintainer test environment pins Django 6.1.3,
a newer non-LTS series, so the starter's Django code is executed there and no
toolkit lane executes 5.2 itself. Move generated applications to the next LTS
series when it ships rather than adding another Copier choice.

The toolkit's Python 3.13/3.14 matrix remains authoritative. A dependency's
declared support for another Python version is not an executed toolkit matrix.
Keep OpenTelemetry API, SDK and instrumentation versions mutually compatible;
do not downgrade the existing SDK to match an independently suggested older
instrumentor.

Use a hyphenated repository/distribution slug and valid Python identifiers for
import packages. Preserve the starter's `src/app` entry-point contract. Within
that package, a Django feature can have native `apps.py`, `models.py`,
`migrations/`, `views.py`, `urls.py`, tests and, when needed, `admin.py`,
`forms.py` and `templates/<feature>/`. App labels and migration histories are
persistent identifiers, not cosmetic names to rewrite during cleanup.

FastAPI features instead use routers, request/response models, dependencies,
use-case services and selected persistence adapters. A small service need not
create an empty domain/application/infrastructure folder for every feature.
The toolkit's own dependency rules do not prohibit Django applications from
using Django's models, forms and admin in their native roles.

### DRF is optional, not a second framework default

Plain Django is sufficient for the generated health application, server-rendered
forms and many small endpoints. Add DRF when a consumer actually needs its REST
serializers, parsers/renderers, generic views, viewsets or browsable API.

| Concern | Django/DRF decision |
| --- | --- |
| Validation | Use forms/model validation or explicit Django boundary validation; with DRF, serializers own wire validation. A return annotation alone does not create a response schema. |
| Routing | Keep native URLconf; use DRF routers only when their resource/viewset conventions fit. |
| Permissions | Choose explicit defaults. DRF defaults to AllowAny; object checks do not automatically filter list querysets or authorize object creation. |
| Pagination | Select a paginator and bounded page size; do not return an unbounded queryset. |
| Schema/client generation | For DRF, prefer a reviewed drf-spectacular integration over its deprecated built-in schema generator; validate the emitted OpenAPI before generating a client. |
| Session authentication | Keep Django sessions/CSRF; enforce CSRF on login as well as authenticated unsafe requests. |
| Tokens | Use an explicit validated token contract for the required clients. DRF's simple token scheme is not automatically a rotating, expiring OAuth implementation. |
| Throttling | Cache-backed DRF throttles are approximate and race-prone; they are neither authorization nor DDoS protection. |

No generated Django DRF, admin, browser-login, Redis, paid AI endpoint or ASGI
serving contract is implied. The existing Django options deliberately reject
FastAPI-only executable integrations instead of emitting code that cannot run.

### Browser and deployment contracts

Prefer a same-origin browser/API topology where practical, with a development
proxy and an explicitly configured production route. A development proxy does
not deploy production routing. CORS is not authentication or CSRF protection.
Cookie-authenticated unsafe requests require CSRF defenses; bearer-token APIs
must not silently acquire a cookie fallback.

Request-size enforcement, application throttling and edge abuse protection
solve different problems. Document the limit, enforcement location, response
shape and distributed behavior. Do not advertise an application throttle as
DDoS protection or a framework upload threshold as a universal body limit.

Production containers must not use reload servers, source bind mounts or
development credentials. Migration and static-collection execution must have
an explicit owner rather than racing in every web replica. Azure readiness
also requires identity, secrets, networking, persistent data, trusted proxy
configuration and observed probes; image generation alone establishes none of
those.

| Boundary | FastAPI | Django |
| --- | --- | --- |
| Request context | Pure ASGI/contextvars; restore the prior value and distinguish child-task inheritance from request lifetime | Native middleware with explicit context cleanup; do not transplant BaseHTTPMiddleware. |
| Errors | Existing RFC 9457 handlers and outer runtime boundary | Native exception/CSRF handlers and method responses; test production DEBUG=false behavior. |
| Body size | Declared-size rejection plus counting bytes actually read through the ASGI receive wrapper | Django memory/upload thresholds are not a universal raw-body limit; state the WSGI/proxy enforcement contract explicitly. |
| Rate keys | Route authentication dependencies run after the middleware limiter; principal quotas require earlier authentication | DRF/user/cache behavior must be configured explicitly; shared replicas need a shared store. |
| CORS | Caller-owned composition; ordinary inner CORS misses generic outer 500 responses | Same-origin needs no CORS package; add reviewed django-cors-headers only for a real cross-origin requirement. |
| HTTPS/proxies | Restrict trusted forwarded peers and prevent direct bypass of the proxy | Set SECURE_PROXY_SSL_HEADER only when the trusted proxy strips and sets the header. |
| Cookies | Explicit session boundary; never silently fall back from bearer headers to cookies | Native Secure/HttpOnly/SameSite policy as applicable; SameSite does not replace CSRF. |
| Static assets | Separate build/static host or explicitly configured server | Use collectstatic when staticfiles is selected, then an explicit static-serving mechanism, not runserver. |
| Shutdown | Lifespan owns pools, credentials, exporters and cancellation | Native process/database lifecycle and explicit credential ownership; no migration in every web-worker startup. |

For either framework, check headers on success, handled failures, unexpected
errors and preflight where supported. Set a product-specific Content Security
Policy, referrer policy and embedding policy for the actual UI. Do not enable
HSTS preload or broad credentialed CORS by copying an unrelated example.

The SPA's runtime configuration is public. `identity=true` may also emit MSAL
browser code when React is selected; it is not exclusively a documentation
flag. Browser sign-in does not implement Django API token validation. Production
SPA hosting and `/api` routing remain an explicit deployment decision, separate
from Vite's local proxy and from API-only Container Apps delivery.

### Azure, migrations and host automation

Use the existing Container Apps foundation rather than introducing a VM or
reverse-proxy fleet solely to host Django. App Service is a viable alternative
for a separately specified workload, but this starter's generated deployment
contract is Container Apps, not both platforms.

Liveness must remain dependency-free. Readiness checks selected dependencies
with a timeout budget that fits the actual platform probe, including connection,
credential and query work. A migration setting that disables statement timeouts
must not silently make serving readiness unbounded. Validate the probe Host and
HTTPS-redirect behavior on the real ingress path.

For schema-changing releases, an operator must arrange an isolated migration
execution with a migration identity, serialization, a deadline and a failure
gate before traffic promotion. A web runtime identity should not own schema
DDL. A suggested Container Apps job is not an emitted or executed job. The
current single-revision deployment must not be represented as a fully
automated expand/migrate/contract rollout.

Ansible is omitted from the managed-container workflow: Compose owns the local
service topology, Docker owns images, Bicep/Terraform own Azure resources and
the pipeline owns application delivery. There are no managed hosts requiring
an additional inventory, playbook or control node. Workstation provisioning is
a separate operator-owned concern, not application deployment or repository
bootstrap. Add host automation only for an actual managed-host requirement.

Copier's transitive `jinja2-ansible-filters` dependency is a template-filter
library, not an Ansible installation or deployment capability. Its dependency
and license records must remain accurate; removing those records would not
remove an Ansible workflow.

Kubernetes is deliberately outside the current setup, including gateway
manifests, Helm charts and AKS bootstrap instructions. A future independently
reviewed opt-in package can reuse the OCI images and health/configuration
contracts without changing application business logic. No dormant cluster
templates, tools or feature switch is necessary now.

### Agentic development

Extend existing capability owners and select only what the consumer needs.
Keep root policy small, language/framework invariants path-scoped and detailed
procedures on demand. Do not add a Django agent roster when the existing
backend, test and review roles can use Django-specific guidance.

MCP documentation lookup is optional and untrusted input. A manifest does not
prove authentication, native discovery or least-privilege enforcement in a
running host. AI application features remain opt-in: bounded jobs, explicit
tool authorization, content-free telemetry, cancellation and evaluations are
more important than adding another agent framework.

Treat **Augment Code** as a separate host-adoption decision, not a synonym for
the existing AI application package. Augment's
[Cosmos skill documentation](https://docs.augmentcode.com/cosmos/config-skills)
describes discovery from project `.agents/skills` and `.claude/skills`, but also
organization/user precedence. That documentation does not certify this kit's
roles, hooks, permissions or APM projections in Augment. Do not add duplicate
portable sources or start a third host's MCP servers automatically. Its
[MCP documentation](https://docs.augmentcode.com/cosmos/config-mcp) distinguishes
connection access from separately referenced secret access; qualification must
use the intended recipient in a new session and a harmless read-only operation.
No repository code was uploaded and no Augment session was configured here.

### Choosing a consumer layout

The existing `src/app` package is the generated composition root. Keep that
entry point stable while adding only the business capabilities the application
actually needs:

| Concern | Django consumer | FastAPI consumer |
| --- | --- | --- |
| Composition | Native settings, URLconf and WSGI; `AppConfig` for selected apps | App factory, routers, dependencies and lifespan |
| Feature ownership | A native app per business capability, not per database table | A feature's router, boundary schemas and use cases |
| Persistence | Models, querysets/managers and app-owned migrations | Selected adapters and consumer-owned Alembic migrations |
| Business logic | Model methods for local invariants; explicit services for multi-step workflows | Pure rules/use cases with injected infrastructure where needed |
| HTTP validation | Forms or explicit Django validation; serializers when DRF is selected | Pydantic request/response models |
| Browser authentication | Native sessions and CSRF for same-origin browser workflows | Deliberately selected bearer or BFF/session boundary |
| Shared identifiers | Preserve app labels, table names and migration dependencies | Preserve published paths, schemas and database identifiers |

Do not move existing migrations, rename Django app labels or substitute ORM
implementations as a cosmetic refactor. Tests should follow feature ownership,
while contract/integration tests exercise the real framework composition.
Introduce framework-independent domain packages only for substantive rules,
not empty layers or a repository wrapper around every Django queryset.

For a new Django REST feature, decide its caller/authentication model first,
then add DRF through the consumer's reviewed manifest and lock. Configure
permissions, queryset filtering, object/create authorization, parser limits,
pagination and schema generation together. Test a denied request and a bounded
list before generating a frontend client. Installing DRF alone establishes none
of these contracts.

### Comment and lint scope

Comments explain non-obvious intent, contracts or constraints; they do not
repeat the code. Apply sentence conventions to prose, not to executable
directives or each physical line of a wrapped paragraph. Keep the canonical
policy and checker aligned before bulk normalization.

The PR template's narrow `markdownlint-configure-file` override for MD041
level 2 is intentional: the template fills the body below GitHub's PR title.
Keep the other Markdown checks enabled. Ignoring the entire template or
globally disabling MD041 would lose unrelated validation.

## Migration and rollback walkthrough

1. Preserve existing consumer edits, answers and locks. Inventory its actual
   framework, database schema, selected APM profile, secrets, native hosts and
   deployment resources.
2. Use a reviewed published template revision. Generate a disposable comparison
   or use Copier's supported update workflow in a clean reviewed consumer
   branch; resolve conflicts without overwriting consumer-owned files. Change
   answers through Copier's supported input options, not by editing its answers
   file. Review template tasks, migrations and extensions before granting trust;
   do not add `--trust` merely to render a template that does not require it.
3. Review the application lock and audit it before installation. Django LTS
   support, DRF compatibility and OTel compatibility are separate checks.
   Adopting the new Python type-check gate changes the development manifest:
   refresh and audit the consumer lock through its normal workflow before
   running locked commands. Preserving a lock during Copier update does not
   establish that it still resolves a changed manifest.
4. Review generated Task/CI changes and APM policy together. Exact profile pins
   and the permitted dependency closure must agree; an APM `*` matches only one
   path segment, not arbitrary nested starter/native paths.
5. Run unit and framework request tests, then generated contract/build checks.
   Test optional integrations with isolated fakes before real disposable
   database, image and browser checks.
6. Run native deployment checks with real production settings without leaking
   values. Verify TLS, host/proxy trust, secret references, RBAC, private DNS,
   data privileges, probe budgets, telemetry and alert delivery.
7. Back up and rehearse compatible data migration separately. Deploy only after
   migration/traffic ordering and the previous image's schema compatibility are
   established.
8. Roll back application/configuration/profile revisions together with their
   locks when safe. A code rollback does not undo destructive schema changes,
   data writes, resource deletions or user sessions; retain the previous schema
   until the rollback window closes.

Copier update correctness between published tags, hosted protection rules and
real data rollback are operator qualification tasks, not established by this
repository's rendering tests.

## Second-pass findings

The broader review found defects beyond missing framework documentation.
These are separate from optional product choices such as installing DRF or
adding a managed-host deployment.

| Finding | Resolution and acceptance |
| --- | --- |
| LLM deadline did not interrupt a blocked provider or capacity wait | Bound the complete operation with a cooperative asyncio deadline; reject nonfinite timeouts and zero capacity. Retain cancellation, retry and breaker regressions. |
| Django accepted trailing-dot allowed-host configuration that Django then rejected | Reject unsupported configuration at startup rather than accepting a value that breaks ordinary requests while probes still succeed. |
| Generated IaC preflight omitted the Django signing-key suffix | Reject literal `APP_SECRET_KEY` alongside other credential values; keep Key Vault references valid. |
| Generated Python CI did not run a type checker | Add the reviewed checker only to Python API projects and route verification through it. Correct preflight guard narrowing and dynamic log-record assertions; test default scope over source, tests and scripts. |
| Container Apps identity selector was coupled to optional telemetry | Emit the configured user-assigned identity selector independently of Application Insights. Test both IaC implementations. |
| Portable deployment smoke accepted redirects | Require an observed 2xx response, not just `curl --fail` success. Authentication redirects are not readiness. |
| Broader instructions contradicted Django-native ownership | Align configuration, ORM, browser-session and middleware guidance; retain native Django and explicit FastAPI boundaries without adding an abstraction layer. |
| Capability discovery and assertions lagged source changes | Include the existing Django capability and copied `chat/` package paths; preserve instruction budgets and update the confirmed-framework assertions. |
| APM examples blurred declared and approved executables | Keep the consumer-root approval boundary explicit; delivery, approval, startup and observed host behavior are different states. |
| Migration and preview documentation overstated permissions | Distinguish migration-owner default privileges from existing-table grants, and deployment preview permissions from the built-in Reader role. |
| Copier tests covered fresh rendering only | Exercise saved answers and updates using disposable local versioned templates; do not equate synthetic revisions with a published release migration. |

Context qualification includes the copied AI package's root and `src/` layouts.
The review found existing per-instruction and aggregate overruns, plus additional
overruns exposed by correcting AI instruction discovery. Condense overlapping
prose and retain detailed guidance at its existing owner; do not raise the
2,500-character/20-line instruction limits or the 12,000-character modeled
per-file context budget. These limits measure the kit's selected instructions,
not unrelated user/plugin context or observed model performance.
The focused guard run passed 225 tests. The worst measured path fell from
14,328 to 11,980 normalized characters across seven instructions; the six copied
AI package paths are now included in the aggregate regressions.

The tagged legacy `llm_port.py.template` was already deleted in the working
baseline. Its current typed contract and policy owners are
[core.py.template](../packages/ai/.apm/skills/kit-llm-client/assets/core.py.template)
and [policies.py.template](../packages/ai/.apm/skills/kit-llm-client/assets/policies.py.template).
Restoring the legacy file would reintroduce a competing owner. See the
[LLM adoption guide](../packages/ai/.apm/skills/kit-llm-client/references/guide.md)
for the explicit adapter and migration boundaries.

### Production sign-off remains separate

Before promoting a generated application, record evidence for each applicable
item, with a named owner and rollback decision:

- Build and start the actual locked Linux image; verify non-root/read-only
  operation, process shutdown, resource limits and dependency startup failures.
- Exercise browser login/logout, CSRF rotation, cookies, preflight, headers and
  production SPA/API routing in the intended browser and HTTPS topology.
- Test direct-origin bypass, forged forwarded headers, raw/chunked upload limits
  and shared quota-store failure under the real ingress configuration.
- Measure Django PostgreSQL readiness end to end, including token acquisition,
  DNS, connect and query work. The documented five-second database settings do
  not establish compliance with a two-second platform probe.
- Rehearse migration identity/default privileges, serialization, backup/restore,
  static/media serving where selected and schema-compatible application rollback.
- Observe Azure private networking, identity authorization, secret rotation,
  probe behavior, telemetry and actual alert delivery.
- Qualify the published APM/template revisions, native host discovery and
  permissions, MCP access/removal and real model-backed evaluations separately.

No arbitrary proxy, Ansible inventory, default DRF dependency or extra agent
framework closes these evidence gaps. They require the consumer's actual
requirements and runtime, not more generated files.

## Grounding

Primary documentation was retrieved on 2026-11-24 over public HTTP without
sending repository source. Recommendations were evaluated against the existing
architecture rather than adopted as a blanket "latest everything" upgrade.
See the [source register](sources.md#framework-and-browser-review-2026-11-24).

The retrieval did not establish the complete DRF 3.18 release-note bodies,
Ansible's full support matrix/Vault pages, or an ACA universal ingress body/rate
limit. No MCP server was started or authenticated to conduct this research.
Current APM documentation describes newer releases too; the pinned 0.35.1 CLI
and its actual tests remain the compatibility authority for this checkout.

## Verification contract

Use the existing [command matrix](../PROJECT.md#commands) and
[test tiers](../tests/README.md). Audit existing owned APM output before
regeneration. Preserve a failing test's original output before retrying.

Report separately:

1. Source/schema and rendering checks.
2. Executed framework request and integration tests.
3. Installed-package and real APM delivery checks.
4. Container, database and browser checks in their actual runtime.
5. Named native-agent/model and hosted Azure checks.

Only the levels actually executed may be claimed. See
[compatibility](compatibility.md), [agentic review](agentic-development-review.md)
and [platform integration](platform-implementation.md) for existing limitations.

## Implemented outcomes

| Area | Implemented and exercised |
| --- | --- |
| Django | Required Django execution (originally 5.2.19; the maintainer environment now pins 6.1.3, and no lane executes the 5.2 series generated applications use); hostile environment/dotenv isolation, safe diagnostics, configuration rejection, signing-app startup enforcement, native error/header handling and credential-context cleanup. Native feature-app migrations and requests were exercised with SQLite; PostgreSQL/identity boundaries used fakes. |
| FastAPI runtime | Oversized decimal Content-Length no longer reaches an unsafe integer conversion. Rollback failure retains the primary exception, including cancellation; safe secondary error attribution survives JSON logging. |
| SPA delivery | React joins local completion and frozen-lock CI gates for both APIs and frontend-only GitHub projects. Azure DevOps emits a separate pinned Bun pipeline. API delivery remains API-only. |
| APM | Generated allowlists match the selected package/MCP closure. Manual policy recognizes nested starter/native identities. Real pinned-CLI policy checks reject unselected dependencies; narrow sessions do not acquire an implicit refactor-skill dependency. |
| Capabilities | Framework-aware middleware, migrations, API/DRF and rate-limit guidance; bounded instructions and explicit resource links remain checked. Comment guidance preserves syntax and identifier exceptions rather than applying a mechanical prose rewrite. |
| Kubernetes | Removed deployment manifests, cluster procedures and enabling instruction scopes. Source and composed-delivery regressions cover removal; protective command denials remain. |

The full offline suite completed with **9,532 passed, 11 failed and 34 skipped**;
branch coverage was **97.03%**, above the 90% requirement. The failures exposed
stale guidance assertions/links, a delivery inventory change, and a unit test
parsing raw Copier Jinja as YAML. Corrections retained the existing budgets and
policy/provenance checks. An expanded focused rerun also exposed an optional-skill
link in a shared instruction; that dependency was removed without relaxing the
resource check. The final affected-file/node rerun passed **461 tests**.
This is a full-run failure followed by verified targeted repairs, not a claim
that a second complete suite ran cleanly.

The affected-contract rerun was:

```powershell
uv run --locked --no-sync pytest `
  tests\unit\core\test_executables.py `
  tests\integration\starter\test_generation.py `
  tests\unit\repo_guards\test_backend_service_capability_resources.py `
  tests\unit\repo_guards\test_prompts_resources.py `
  tests\unit\repo_guards\test_ratelimit_resilience_resources.py `
  tests\integration\delivery\test_package.py::test_relocated_package_cli_with_injected_workflows `
  tests\unit\delivery\test_catalog_inputs.py::test_catalog_valid_source_inventory_and_render_remain_unchanged `
  tests\unit\delivery\test_contracts.py::test_real_package_contract `
  -n 0 --no-cov -q --tb=short
```

Final independent diff review identified a portable/Copier mismatch: the
portable Django settings loader accepted trailing-dot allowed-host entries
that native Django rejects at request time. The retained regression first
failed for both portable exact/suffix cases while the Copier cases passed.
The portable validator now rejects those entries, preserving valid exact and
leading-dot suffix forms. The same public-loader configuration matrix exercises
both actual artifacts without modifying shared renders:

```powershell
uv run --locked --no-sync pytest tests\integration\starter\test_django.py `
  -k rejects_invalid_configuration -n 0 --no-cov -q --tb=short
```

All **24 cases passed**. The same independent reviewer approved the bounded
resolution with no additional tightly coupled findings.

The initial static attempt required format/lint reruns after an unrelated
temporary tree disappeared. A later static pass found only one formatting
issue in a concurrently changed generated-typecheck regression; the assertion
was formatted without changing its behavior. `task verify -- format` then
checked **1,176 files** successfully. The final `task verify -- static` passed
all **17 gates**, including types, nine architecture contracts, source/profile
integrity, licenses and all 31 APM ownership/audit checks. No exclusion or lint
rule was weakened.

The earlier integration's pinned Markdown check did **not** repeat its initial
zero-issue result. With the staged Markdown configuration at that point, it
checked 715 files and reported **1,562 issues in 291 files**. That check applied
MD013's 120-column limit to GFM tables too; long tables in this report were among
the failures. The staged configuration was not reverted, and no suppressions
were added. Reconcile the intended Markdown policy and migrate the affected
documentation before claiming a clean Markdown gate.

APM qualification has a remaining execution blocker; the full smoke did not
pass:

| Invocation | Observed result |
| --- | --- |
| `task apm:smoke` | Copilot installation, compilation, audits and frozen replay passed; Claude frozen installation exceeded the default 120-second deadline. |
| `task apm:smoke -- --timeout-seconds 300` | All three relocated native combinations passed: Copilot (18 roles), Claude (18), and both (36). The first composed selection, fullstack, then exceeded 300 seconds during `install --target copilot,claude --no-trust-bin`. |
| Composed-only retry from a local temporary snapshot | Copied 2,183 current tracked/unignored working files outside OneDrive and invoked the unchanged [composed-source runner](../scripts/apm_smoke.py) with the same four selections, assertions and 300-second deadline. Source validation, composition provenance and policy status passed, but fullstack installation again timed out. The remaining three selections were not reached. |

The second attempt's native frozen replays took 152.0 seconds for Copilot,
227.4 seconds for Claude and 180.1 seconds for both. These passes do not establish
compliance with the default 120-second limit. Moving only the source/fixture
snapshot did not resolve the composed-install timeout; its cause is not proven.
No APM pin, default deadline, policy, provenance or resource assertion was
weakened. Investigate the pinned CLI's execution cost on a controlled host and
complete the full composed smoke before release qualification.

Local replacement fixtures do not establish remote release resolution or
native IDE execution. Container, browser, database and cloud qualification
remain separate from these CLI checks.

### Remaining production qualification

- **Django PostgreSQL readiness:** the existing per-operation limits do not
  establish a 2-second end-to-end platform deadline. Qualify actual identity,
  DNS, database transport/cancellation and the deployment probe budget.
- **Containers and external services:** Docker's Linux daemon was unavailable.
  No production image, live PostgreSQL/Redis, Azure deployment or telemetry
  export is certified by these offline tests.
- **Frontend:** hosted CI, the opt-in dependency-install/build test, a real
  browser, production static hosting/routing and server-side Django token
  validation remain separate checks.
- **Tool-backed skips:** reviewed AzAPI provider mirrors, generated Terraform
  initialization, actionlint, an identity-runtime wheel and some optional
  service tools were unavailable or explicitly opt-in. No test silently
  installed them or represented variable-only checks as provider validation.
- **Operations:** register required CI checks, supply reviewed pins/digests,
  implement migration/traffic ordering, and rehearse rollback with the actual
  application schema before release. No cloud or repository publication occurred.
- **Host performance:** two existing fast-tier cases exceeded the local
  60-second budget under this shared OneDrive checkout. Their assertions and
  budgets were not relaxed; this run does not certify CI timing.

## Coordinated follow-up qualification

This follow-up retained the existing implementation and concurrent work. Its
additional changes address actual defects rather than introduce another
framework abstraction, scaffolding engine or agent roster. The intended reader
is the maintainer deciding whether a generated consumer can proceed to release
qualification; the evidence below is not production certification.

### Reviewed corrections

- LLM policies enforce a cooperative overall deadline across capacity waits,
  provider calls and retries, reject nonfinite timeouts and reject zero capacity.
  The focused policy/managed-prompt run passed 51 tests. Cancellation-resistant
  or blocking provider code can still overrun a cooperative deadline.
- Generated Python APIs declare the toolkit's reviewed `ty` pin and run its normal project scope
  through the existing Task/CI workflow. Real narrowing and async token-provider
  fixes avoid casts and suppressions. Nineteen focused typing cases, 105
  neighboring starter cases and 12 rich generated-project checks passed.
  Non-Python selections do not acquire this development dependency.
- Django host validation, signing-key rejection, native framework guidance and
  copied AI-package discovery were aligned. Context limits were not increased:
  the worst measured aggregate fell from 14,328 to 11,980 normalized characters.
- Container Apps identity selection is independent of telemetry. Deployment
  smoke checks require an actual 2xx response instead of accepting redirects.
  The independent reviewer found two remaining App Service slot checks using
  `curl --fail` alone. Both were corrected after the new regression produced
  two failures and ten passes. The entire shell-gate file then passed 164 tests:

  ```powershell
  uv run --locked --no-sync pytest `
    tests\integration\delivery\test_shell_gates.py -n0 -q
  ```

  The same read-only reviewer confirmed that both checks now reject redirects,
  preserve production swap-back and have success/redirect coverage. The finding
  is closed; no additional high-confidence defect was identified in that bounded
  review. This does not resolve the incomplete full-suite run.

### Full-suite attempt and bounded diagnostics

With `RUNTIME_TEST_WHEEL` pointing at the locally built runtime wheel,
`task verify` passed lock consistency and all 17 static gates, including nine
architecture contracts and all 31 checkout APM audit checks.

The test stage collected 9,691 tests on Python 3.13.3 with four workers. After
approximately 75 minutes it ended abnormally near 86% progress, following two
failure markers, seven setup-error markers and a worker-down failure. The shell
reported exit code -1 without a complete failure or coverage summary. This is
an unsuccessful full verification, not a passing aggregate or a new coverage
measurement. The shared failure cache also contains obsolete tests and cannot
identify every failure from this attempt reliably.

The **post-review** `task verify -- static` did not preserve the earlier green
result. Thirteen gates passed, including source, architecture, documentation and
all 31 APM audit checks; format, lint, types and conventions failed. Newly
concurrent work introduced findings in the
[workload coordinator](../scripts/workload.py),
[runtime AI tests](../tests/integration/runtime/test_ai.py),
[verification workflow tests](../tests/unit/repo_guards/test_devtool_workflow.py),
[workload-context tests](../tests/unit/repo_guards/test_workload_context.py) and
[runtime AI boundary](../packages/runtime/src/platform_kit_runtime/ai.py).
Findings include formatting, exception naming, an obsolete context-manager
return annotation, assertion/import structure and docstring/constant contracts.
These in-progress changes were not overwritten or silently repaired by the
follow-up coordinator. A stable, coordinated working tree is required before
the final gates can be certified.

A bounded diagnostic run passed 163 tests:

```powershell
$gateway_test = 'tests\integration\starter\test_services.py::' +
  'test_generated_gateway_uses_existing_runtime_without_provider_sdks'
uv run --locked --no-sync pytest `
  tests\integration\runtime\test_ai_sdk.py `
  tests\integration\runtime\test_ai.py `
  $gateway_test `
  -n 0 --no-cov -q --tb=short
```

The consolidated changed-behavior run then produced **556 passed, five skipped,
one setup error** in 6,226.44 seconds:

```powershell
uv run --locked --no-sync pytest `
  tests\unit\repo_guards\test_llm_policy_resources.py `
  tests\unit\repo_guards\test_managed_prompt_resources.py `
  tests\unit\repo_guards\test_context_budget.py `
  tests\unit\repo_guards\test_backend_service_capability_resources.py `
  tests\integration\starter\test_django.py `
  tests\integration\starter\test_environments.py `
  tests\integration\starter\test_rendering.py `
  tests\integration\starter\test_services.py `
  tests\integration\starter\test_updates.py `
  -n 0 --no-cov -q --tb=short --maxfail=1
```

The error was a 180-second timeout while Copier seeded the Django/React update
fixture, before its assertions ran. The original seven-test update run and a
reverse-order run with adjacent cases had passed seven and 50 tests,
respectively; those earlier successes do not turn this later timeout into a
pass. Four skips require the reviewed AzAPI mirror; the fifth requires the
reviewed Azure trace exporter. No missing dependency was installed to hide a skip.
Another independent runner was also exercising Copier in this shared checkout;
the cause of the timeout is not proven, and its processes were left untouched.

Separate runtime verification passed 1,226 tests with two documented skips.
The subsequently built wheel passed its extracted-package check. Four native
Compose configuration combinations passed, but Docker's Linux daemon was
unavailable: no image build or started container is certified.

### APM and remaining release gates

The follow-up's `task apm:smoke -- --timeout-seconds 300` passed the three native
selections with 18, 18 and 36 roles, including frozen installation and audits.
Its composed fullstack audit then timed out after 300 seconds during cache-only
replay. This is distinct from the earlier installation-timeout attempts recorded
above. Default attempts also failed at Windows fixture relocation or a
120-second frozen install. The full composed matrix remains unqualified; see
[the compatibility record](compatibility.md).

Before calling the repository or a generated application release-ready:

1. Reproduce the full-suite failures and Copier timeout without competing runs,
   retaining early failure diagnostics. Complete the unchanged verification
   gates; do not increase budgets or replace failures with skips.
2. Reconcile the separately recorded Markdown-policy findings and migrate the
   affected documentation. The local-link documentation gate is not proof of a
   clean Markdown lint run.
3. Complete the pinned APM composed-source matrix and qualify published template
   updates. Refresh and audit consumer locks when adopting the new type-check
   dependency; preserving old lock bytes is not dependency resolution.
4. Execute the production sign-off checklist for actual images, browser flows,
   databases, Azure identity/networking, migrations, probes and telemetry.
   Optional telemetry typing and Python 3.14 were not fully exercised here.

No publication, cloud deployment, global agent setup or real data migration was
performed. Existing staged and unstaged work was preserved.
