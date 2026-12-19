# Starter foundation

The root [Copier configuration](../../copier.yml) renders APM onboarding and an
optional executable FastAPI or Django service. It installs nothing, starts nothing,
queries no cloud account and does not initialize or publish a repository.

Copier is development-only tooling. Its GPL `jinja2-ansible-filters`
dependency is accepted under a dated, scope-tested [license
decision](../../docs/dependency-security.md#copier-development-tool); generated
projects never depend on it.

## Choices

- `kind`: library, backend, frontend or fullstack development guidance.
- `ai`: AI development guidance, not an executable model service.
- `identity`: identity development guidance; with React, also emits the optional
  MSAL browser integration. Browser sign-in does not protect backend endpoints.
- `service`: `none` (default) or `api` for backend/fullstack.
- `web`: `none` (default) or `react` for frontend/fullstack. The Vite development
  proxy connects the SPA to the API; production hosting/routing is a separate
  operator decision. See the generated `web/README.md`.
- API-only `framework`: `fastapi` (default) on the async `platform-kit-runtime`,
  or `django` (5.2 LTS) on Django's own settings, system checks, ORM and test
  client, served by gunicorn. Django supports `data`, `telemetry`, `iac`, `ci`
  and `registry`. It rejects `cache`, `auth` and `ai_service`, which are
  FastAPI runtime features. Django migrations run as a release step, never at
  startup.
- API-only `data`: `none` (default) or `postgresql`.
- API-only `cache`: `none` (default) or `redis` shared rate limiting.
  Copier rejects `redis` with Azure IaC because no supported Entra
  renewal/shutdown lifecycle exists for Azure Redis; local Redis with
  `iac=none` is supported. No key fallback is supplied.
- API-only `auth`: `none` (default) or `entra-bearer`.
- API-only `ai_service`: `none` (default) or internal `text` generation.
- `ai_agents`: `false` (default) or the internal FastAPI agent handler. Requires
  `service=api`, `framework=fastapi`, `ai_service=text`, `auth=entra-bearer`
  and `iac=none`. This selection does not provision model deployments.
- `ai_jobs`: `false` (default) or owner-scoped job handlers and a one-step
  worker. Requires `ai_agents=true` and `data=postgresql`. See
  [storage and scheduling](#opt-in-to-agents).
- API-with-IaC `telemetry`: `none` (default) or `application-insights` for
  managed-identity-authenticated traces. Console diagnostics and platform
  alerts do not depend on this choice.
- `iac`: `none` (default), `bicep` or `terraform`; selected IaC with the API adds
  dev/test/staging/prod parameter files and deployment templates. Rendering
  itself never creates resources. An approved deployment provisions only
  selected PostgreSQL/text-AI services.
- API-only `deployment_target`: `none` (default) or `existing-container-app`.
  The opt-in target requires `iac=none` and `registry=acr`; it generates
  digest-pinned image/deploy workflows for an existing platform-owned Azure
  Container App and ACR, but no infrastructure or resource configuration.
- API `registry`: `acr` (default with IaC or the existing-app target; OIDC push,
  while the selected IaC stack or platform configures image pulls) or `ghcr`
  (public GHCR image; dev/evaluation only).
- `ci`: `github` (default) applies to every kind. It always adds Dependabot,
  CI-gated auto-merge of non-major updates and an importable ruleset; projects
  without the API or React CI get a toolkit-free `Check` workflow that runs the
  `task ci` commands.
  See the generated README's *Dependency updates*. `azure-devops`
  requires an API and extends pinned delivery templates; IaC or
  `existing-container-app` requires `registry=acr`. React adds a separate
  required Bun pipeline on Azure DevOps. Only the selected system's files are
  emitted.
- Azure DevOps `renovate`: `false` (default) or `true` for a scheduled Renovate
  pipeline whose pull requests auto-complete once branch policies, including
  the `ci.yml` build validation, pass. Image, Compose and pipeline updates wait
  for review.
- `kit_commit`: empty for capability-only adoption; an API or React CI requires
  an explicit, reviewed 40-character lowercase hexadecimal commit, excluding
  all-zero values.
- `agent_provider`: Copilot, Claude or both.

Executable AI/identity choices also select their corresponding APM guidance.
No automatic HEAD discovery occurs: a dirty checkout is not a reviewed release.
No credentials, alert destinations or provider secrets belong in Copier answers.

```powershell
uv run --locked --no-sync copier copy --defaults `
  --data project_name=my-app --data kind=backend --data service=api `
  --data kit_commit=<reviewed-published-40-character-sha> `
  . <empty-destination>
```

The reviewed commit must be published and contain `packages/runtime`; the
runtime's uv Git source uses `rev`, not an unpublished tag or mutable branch.
APM profiles separately retain their reviewed release coordinates. Nothing in
offline generation proves that those remote artifacts are available.

## Upgrade an existing workspace

With a clean consumer checkout and its committed `.copier-answers.yml`, run
`copier update --vcs-ref <reviewed-tag>` using the reviewed Copier installation.
When the update also changes runtime or delivery pins, follow the
[delivery upgrade guide](../delivery/docs/consuming.md#versions-and-upgrades)
for the matching `kit_commit`. Review the diff and resolve conflicts before
committing; see [Copier's update behavior](https://copier.readthedocs.io/en/stable/updating/).

For Copilot, the starter checks committed question defaults in `task verify`
and CI. If the update conflicts with a customized editor file or preserves an
intentional deletion, review the
[two-key merge](../shared/.apm/skills/kit-editor/references/workspace-settings.md#adopt-the-copilot-question-defaults)
instead of replacing the settings file. Preserve local approvals and keep the
file checked by the starter as strict JSON (no comments or trailing commas).
APM installs guidance, not editor settings. For multi-root projects, put the
values in the `.code-workspace` file's `settings` block and pass that strict-JSON
file to `scripts/check_chat_settings.py` in the verification task.
React-only projects pin the Task binary that the reusable CI workflow invokes
in their `dev` dependency group; refresh and review `uv.lock` when an update
changes that pin.

## Fast local path

The default API needs Python 3.13+, uv 0.12/0.13, Git and Task, but no Azure
account, Azure CLI login, Docker or APM installation:

```sh
cp .env.example .env
task local:setup
task start
```

In PowerShell, use `Copy-Item .env.example .env`. Review the file first and never
overwrite existing configuration. Selected services need their required
settings and local dependencies before startup.

The first task resolves/audits/installs the application environment. Review and
commit `uv.lock`; startup uses the existing lock without syncing.
Agent capability installation remains the separate `task setup` workflow.
`task check` is the inner loop: it writes Ruff fixes and formatting, checks
types and runs the fast application tests. `task verify` is the read-only gate
that also checks APM ownership; use
`task test -- tests/test_health.py -k live` for focused application feedback.
Selected React adds `web:check` to verification and `web:ci` to CI, including
frontend-only projects. Review and commit `web/bun.lock` before frozen CI runs.
Web checks do not build a release artifact; run `bun run build` in `web/`.
With no selector, pytest discovers only the application tests, not installed
capabilities. Ruff and pytest configuration remain in dedicated files. The API's
`ruff.toml` selects the toolkit's rule families, banned APIs and import policy
with Ruff's default complexity limits, and excludes installed capabilities.
Python APIs also pin the toolkit's reviewed `ty` release, taken from the
toolkit's own dev group at render time. For a standalone type check, run
`uv run --locked --no-sync ty check` from the project root.
`task check`, `task verify` and both CI adapters reach that gate, including
API-plus-React projects. No-service projects receive neither `ty` nor the
Python type gate.
Every render includes `.editorconfig` and `.gitattributes` that keep files UTF-8
with LF line endings. Python and the React scaffold use an 88-column formatter
width; Markdown and YAML use 120 columns. The image creates its non-root user from one
`APP_UID`/`APP_GID` definition, so Compose needs no `user:` override.

Every rendered project includes workspace watcher/search exclusions and a
read-only OneDrive preflight before setup, verification and API development
tasks. Keep checkouts outside sync roots; editor exclusions do not configure
sync clients or antivirus. The API remains serial (no xdist dependency), keeps
temporary test trees only for failures, and restricts Uvicorn reload to `src`.
Run heavy workflows sequentially, including across agent worktrees. Changes to
this source reach generated projects only through a reviewed Copier update;
rendering never modifies existing projects or user-global settings.

The generated API has health routes, safe error responses and explicit
stdlib structured logging with correlation filtering. Raw access URLs, headers,
bodies and exception text are not serialized; Uvicorn raw access logging is off.
Errors retain logger/module/function/line, exception class and bounded traceback
frame identifiers, without filenames, source lines or locals. Configuration
failures report declared field names and cause class, with no exception context.
React is optional. There is no business logic, application schema, migration or
seed data.

## Opt-in executable services

FastAPI reads settings in `src/app/settings.py`; Django reads typed environment
values in `src/app/environment.py` and maps them to native Django settings.
Process environment overrides local
`.env`, which overrides defaults. `.env.example` documents local settings;
`.env.dev.example`, `.env.test.example`, `.env.staging.example` and
`.env.prod.example` document the same selected features for every cloud stage,
including when IaC is not selected. Copy exactly one example to `.env`; stage
files are never auto-loaded or merged. Real `.env` and `.env.*` files are
git-ignored, while secret-free examples remain tracked. Remote examples keep TLS
enabled and require operator-supplied endpoints and credentials/identities.
Missing or invalid required configuration fails without credential values.
Disabled features install/import no optional service libraries.

The runtime integrations below are FastAPI-specific. Django's selected
PostgreSQL integration uses its native ORM/backend and connection lifecycle,
not SQLAlchemy or FastAPI dependency injection. Django does not
generate the Redis, bearer-auth or text-generation integrations.
Its test settings discard inherited application/Azure/telemetry configuration
and disable `.env` before loading synthetic settings. Installed signing apps
require a stable secret at Django startup, not just when a system check is run.
Each new Entra database connection owns and closes its credential acquisition
context. PostgreSQL readiness is not qualified against the Container Apps
2-second probe deadline; see [deployment limitations](DEPLOYMENT.md#django-services).

- PostgreSQL composes the runtime database factory, readiness probe and disposal
  lifespan. The database is on `app.state.database` for session injection.
  Password authentication remains the local default. Explicit
  `APP_POSTGRES_ENTRA_AUTHENTICATION=true` requires
  `APP_POSTGRES_MANAGED_IDENTITY_CLIENT_ID` (a user-assigned identity client UUID),
  TLS and no password variable. It uses `ManagedIdentityCredential`, never
  `DefaultAzureCredential` or ambient CLI login, and closes the credential after
  the database lifespan, including startup failure. The runtime `database`
  extra already supplies `azure-identity`.
- Redis composes the runtime shared rate store with bounded client timeouts and
  shutdown. `APP_RATE_LIMIT` is mandatory. The runtime fails open on cache
  outage; this is not a billing or authorization boundary.
- Entra bearer uses the public validator lifecycle and guards the technical
  `/technical/identity` endpoint with explicit required scopes/roles. There is
  no browser login or business route. Health remains public.
- Text generation puts the runtime `TextGenerator` on app state during serving,
  with no paid anonymous endpoint or automatic inference call. Consumers inject
  it into their authorized application service. The lifespan closes the SDK
  pool before releasing the credential, including on failed startup.

### Opt in to agents

Add `--data framework=fastapi --data auth=entra-bearer --data ai_service=text
--data ai_agents=true --data iac=none` to the API copy command. Pin a published
revision containing the [agent runner](../runtime/docs/ai.md#bounded-agents)
and any selected job APIs, then refresh and review the consumer lockfile.
Configure the generated bearer settings and `APP_AI_MODEL`, `APP_AI_API_BASE`,
`APP_AI_ENTRA_AUTHENTICATION=true`, `APP_AI_MANAGED_IDENTITY_CLIENT_ID`,
`APP_DECISION_ENDPOINT`, `APP_DECISION_DEPLOYMENT` and `APP_DECISION_THRESHOLD`
as described in the generated README. Use a tool-capable Azure chat deployment and a
user-assigned managed identity, not a key or a gateway.

Run `task test -- tests/test_agents.py` in the rendered API with its reviewed
dependencies installed. The internal `app.agents.handle_agent` checks the
normal API permissions and delegated `Agent.Run` scope before inference.
No public inference endpoint or automatic paid startup probe is added. Handle
`review` without a generated answer. The lifespan closes the agent clients and
text pool before closing the shared credential.

For resumable work add `--data data=postgresql --data ai_jobs=true` (default
`false`). The [job contract](../runtime/docs/ai.md#resumable-jobs) covers
schema migration, storage approval, deadlines, cancellation and repeated
inference after worker loss. `python -m app.agent_worker` is a finite,
separately scheduled process. Neither copying nor starting the API schedules
jobs or changes a database. Keep `ai_jobs` off for interactive-only services.

### Local service dependencies

Only opted-in PostgreSQL/Redis containers appear in Compose, behind explicit
profiles. Configure `.env`, start selected profiles and run the local API.
For containerized app execution, Compose overrides dependency hosts to service
names. Host-process settings use loopback; published ports bind to loopback.
Remote databases require TLS. Remote Redis requires TLS and private networking.

## Verification boundaries

See the [deployment guide](DEPLOYMENT.md) for deployment contracts and operator
prerequisites. Cloud provisioning assigns the runtime identity to ACA, but a
separate PostgreSQL Entra administrator must create its database principal and
grant least-privilege access. The app is never silently made an administrator.
Private data-plane checks need a VNet/DNS-capable runner; production uses an
internal ACA environment, not app-only ingress isolation. Deployment keeps exact
stages, separate Terraform state keys, protected preview/apply and immutable pins.

Generated tests use synthetic configuration and dependency substitutes; they are
not live database, Redis, Entra, model, image or cloud certification. Selected
authentication needs a real registration/JWKS access to validate real tokens.
Real AI inference needs separately approved provider credentials and may cost
money. Production migrations, secrets, federation, permissions and approvals
remain consumer/operator work.

Local API startup requires the pinned toolkit source to be reachable and
dependencies to be installed. `task start` serves the API on loopback port
8080. The [deployment guide](DEPLOYMENT.md) covers cloud provisioning and
release prerequisites.

For the systematic architecture, DRF, browser-security, Ansible and migration
decisions, see the [framework review](../../docs/framework-modernization.md).
