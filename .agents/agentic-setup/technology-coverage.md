# Technology coverage

This matrix maps technologies to the capability that owns guidance for them:
the instruction that applies automatically by file pattern (`applyTo`), the
skill an agent loads on demand, and any native role rendered from that bundle.
It was derived from [catalog.json](../../catalog.json) and the package contents
at the time of writing.

The library is being expanded concurrently, so treat this page as a map, not a
count. The authoritative sources are the catalog, each bundle's `.apm/` tree,
and the commands under [Regenerate and verify](#regenerate-and-verify).

## Bundle to profile membership

A bundle reaches every profile that selects it directly or through `extends`
(see [profiles](profiles.md)).

| Bundle | Path | Effective profiles |
| --- | --- | --- |
| toolkit | `.` (root `.apm/`) | toolkit |
| shared | `packages/shared` | every profile |
| backend | `packages/backend` | backend, fullstack, ai |
| frontend | `packages/frontend` | frontend, fullstack |
| coordination | `packages/coordination` | fullstack |
| iac | `packages/iac` | iac |
| workflows | `packages/workflows` | workflows |
| ai | `packages/ai` | ai |

Feature profiles combine with a base profile, for example
the effective selection `fullstack` plus `iac`.

## Matrix

Instruction and skill names omit the `.instructions.md` and `SKILL.md`
suffixes. The roles column is a best-fit pointer chosen from each role's
description, and a role is listed only in the section of the bundle whose skill
asset defines it, because that is the bundle that delivers it.

### Cross-cutting (shared bundle)

| Technology or concern | Instruction (`applyTo`) | Skills | Roles |
| --- | --- | --- | --- |
| Safety baseline for all files | `kit-safety` (`**`) | `kit-verify-change` (quality-gate catalog) | `kit-security-reviewer` |
| Secure coding (untrusted input, files, subprocesses, outbound requests, deserialization, secrets, crypto) | `kit-safety` | `kit-secure-code` | `kit-security-reviewer` |
| Dependency supply chain (lockfiles, pins, SBOMs, provenance, compromised packages) | none | `kit-supply-chain` | `kit-security-reviewer` |
| Markdown documentation, Mermaid diagrams and docstrings | `kit-docs`, `kit-markdown` (`**/*.md`) | `kit-documentation` | `kit-docs-writer` |
| Community files, templates and `.env.example` | `kit-repository-files` (`README.md`, `CONTRIBUTING.md`, `SECURITY.md`, `**/.env.example`, `.github/**/*.md`) | `kit-repository-setup` | `kit-docs-writer` |
| Agent configuration (`AGENTS.md`, `CLAUDE.md`, Copilot instructions, `.claude/`, `.apm/`) | `kit-agent-config` | `kit-agent-runtime`, `kit-create-skill` | none |
| Prompt files, discovery descriptions and always-on context budgets | `kit-prompt-files` (`**/*.prompt.md`, `**/*.instructions.md`, `**/SKILL.md`, `**/*.agent.md`, `**/AGENTS.md`, `**/CLAUDE.md`) | `kit-context-engineering`, `kit-create-skill` | none |
| Project knowledge (`PROJECT.md`, `OWNERSHIP.md`, `llms.txt`, `memories/`, knowledge base) | `kit-knowledge` | `kit-context-onboarding` | `kit-codebase-researcher` |
| Project memory, decisions, lessons and handoffs | `kit-knowledge` | `kit-project-memory` | `kit-codebase-researcher` |
| Self-review and feedback loops | none | `kit-feedback-loop` | `kit-code-reviewer` |
| Tests (`test_*.py`, `*_test.py`, `*.test.*`, `*.spec.*`, test directories) | `kit-test`, `kit-tdd` | `kit-test-first`, `kit-verify-change` | `kit-test-author` |
| Architecture boundaries | `kit-layer-placement` (layer directories) | `kit-hexagonal-architecture` | `kit-planner`, `kit-code-reviewer`, `kit-deep-thinking` (hidden adviser) |
| Planning and cross-file consistency | none | `kit-change-plan`, `kit-consistency`, `kit-parallel-work` | `kit-orchestrator`, `kit-planner`, `kit-code-reviewer` |
| Subagent delegation with owned paths and handoff checks | none | `kit-subagent-delivery`, `kit-parallel-work` | `kit-orchestrator` |
| Refactoring, readability and modernization | `kit-readability` (Python, TypeScript, JavaScript) | `kit-refactor` | `kit-refactor` (hidden worker), `kit-deep-thinking` (hidden adviser) |
| Defect diagnosis and repair | none | `kit-test-first` | `kit-debug` |
| Editor assistance and MCP servers | none | `kit-editor` (integration catalog, inactive examples), `kit-mcp-integration` | none |
| Release readiness | none | `kit-release` | `kit-devops-implementer`; `kit-orchestrator` |

### Backend (backend bundle)

| Technology or concern | Instruction (`applyTo`) | Skills | Roles |
| --- | --- | --- | --- |
| Python services, adapters and idioms | `kit-backend`, `kit-python-conventions` (`**/*.py`) | `kit-python-service` | `kit-test-author`, `kit-backend-implementer` |
| FastAPI app factory, lifespan, dependency injection, routers, middleware and health | `kit-fastapi` (`**/api/**/*.py`, `**/main.py`, `**/middleware/**/*.py`) | `kit-fastapi-service`, `kit-api-contracts` | `kit-backend-implementer` |
| Django 5.2 LTS, native apps/ORM, settings, health, migrations and optional DRF APIs | `kit-django` (settings, apps, views, models, middleware, migrations, URLconf and entry-point Python paths; confirm Django before applying) | `kit-django-service`, `kit-api-contracts` | `kit-backend-implementer` |
| API authentication and authorization (OAuth, OIDC, JWT, JWKS, roles) | `kit-auth` (`**/auth/**/*.py`, `**/security/**/*.py`) | `kit-auth` | `kit-backend-implementer` |
| Python packaging | `kit-python-packaging` (`**/pyproject.toml`, `**/*.spec`, `**/MANIFEST.in`, `**/setup.cfg`) | `kit-python-package` | `kit-backend-implementer` |
| Python CLI and SDK entry points | `kit-python-conventions` | `kit-cli-tool` | `kit-backend-implementer` |
| HTTP APIs and API specifications | `kit-backend`, `kit-api-specs` (OpenAPI, AsyncAPI, GraphQL files) | `kit-api-contracts` | `kit-contract-iac-lint` |
| Black-box API tests (Postman or Newman, Bruno, `.http` files, Schemathesis) | none | `kit-api-testing` | `kit-test-author` |
| Application configuration, secrets and LLM experiment sweeps | `kit-pydantic-v2` (`**/*settings.py`) | `kit-config` | none |
| SQLAlchemy 2 repositories, unit of work, PostgreSQL and SQLite adapters | `kit-sql` (`**/repositories/**/*.py`, `**/persistence/**/*.py`), `kit-database` | `kit-sql-persistence` | `kit-backend-implementer` |
| SQL migrations and Alembic | `kit-database` | `kit-database-migrations` | none |
| Neo4j graphs and Cypher | `kit-cypher` (`**/*.cypher`, `**/graph/**/*.py`) | `kit-graph-database` | none |
| Domain model | `kit-domain` (`**/domain/**`, `**/core/**`) | `kit-domain-model` | `kit-ddd` (hidden adviser) |
| Specification-driven design | none | none | `kit-sdd` (hidden adviser) |
| Pydantic v2 | `kit-pydantic-v2` (DTO, schema, request, response, settings files) | `kit-pydantic-v2` | none |
| Polars 2 | `kit-polars-v2` (polars, dataframe, analytics files) | `kit-polars-v2` | none |
| Jinja templates | `kit-jinja-templates` (`**/*.jinja`, `**/*.j2`, template files) | `kit-jinja` | none |
| Prompt files in Python services | `kit-prompt-registry` (`**/*prompt*.py`, `**/prompts/**` code and template files) | `kit-jinja` | none |
| In-process memoization, Redis-compatible caches, HTTP response caching and invalidation | `kit-cache-usage` (cache and Redis paths) | `kit-caching` | `kit-backend-implementer` |
| Application rate limits (per user, tenant or cost) with a shared store | `kit-fastapi` | `kit-fastapi-service` | `kit-backend-implementer` |
| Timeouts, deadlines, retries with jitter, circuit breakers and bulkheads | `kit-python-conventions` | `kit-python-service` (resilience reference) | `kit-backend-implementer` |

### Frontend (frontend bundle)

| Technology or concern | Instruction (`applyTo`) | Skills | Roles |
| --- | --- | --- | --- |
| TypeScript and JavaScript | `kit-typescript`, `kit-frontend` | `kit-react-feature` | `kit-frontend-implementer` |
| React components | `kit-react` (`**/*.tsx`, `**/*.jsx`) | `kit-react-feature`, `kit-component-library` | `kit-frontend-implementer` |
| CSS and SCSS | `kit-css` | `kit-component-library` | none |
| Design tokens, Tailwind v4 themes, dark mode, shadcn/ui theming and Storybook | `kit-design-tokens` (`**/theme.css`, `**/tokens.css`, component `.tsx` files), `kit-css` | `kit-design-system`, `kit-component-library` | none |
| Vite, Bun, `tsconfig`, client environment variables, bundle budgets and source maps | `kit-frontend-tooling` | `kit-frontend-build` | `kit-frontend-implementer` |
| Vitest and Playwright | `kit-frontend-tooling` | `kit-frontend-testing`, `kit-browser-tests` | none |
| Browser sign-in (OIDC, token renewal, logout, route guards, 401/403) | `kit-frontend` | `kit-client-auth` | `kit-frontend-implementer` |
| Accessibility and UI review | `kit-frontend` | `kit-accessibility`, `kit-ui-review` | none |
| Forms | `kit-frontend` | `kit-forms` | none |
| Routing and URL state | `kit-frontend` | `kit-routing` | none |
| Remote data and client state | `kit-frontend` | `kit-state-data` | none |
| WebSocket and event streams in the browser | `kit-frontend`, `kit-realtime-client` | `kit-client-realtime` | none |
| Public runtime configuration | `kit-frontend` | `kit-runtime-config` | none |
| Browser defect diagnosis | `kit-frontend` | `kit-browser-debugging` | none |

### Cross-stack (coordination bundle)

| Technology or concern | Instruction | Skills | Roles |
| --- | --- | --- | --- |
| Backend and frontend contract changes | none | `kit-fullstack-workflow` | `kit-orchestrator` (coordinator) |
| Shared routes, event names, enum values and error codes | `kit-naming-registry` (`**/naming_registry.json`, `**/naming_registry.schema.json`, `**/registry/**`) | `kit-naming-registry` | `kit-orchestrator` (coordinator) |

### Infrastructure (iac bundle)

| Technology or concern | Instruction (`applyTo`) | Skills | Roles |
| --- | --- | --- | --- |
| Bicep and ARM, Azure what-if (bicep feature) | `kit-bicep`, `kit-iac` | `kit-azure-validation`, `kit-infra-review` | `kit-infra-reviewer` |
| Terraform plans on Azure with `azurerm` and `azapi` (terraform feature) | `kit-terraform`, `kit-iac` | `kit-terraform-validation`, `kit-infra-review` | `kit-infra-reviewer` |
| Azure IaC tool choice and migration (Bicep, ARM, Terraform) | `kit-iac` | `kit-infra-review` (IaC selection reference) | `kit-infra-reviewer` |
| Azure API management and gateways (API Management, Front Door, Application Gateway) | `kit-api-management` (APIM, policy and gateway paths) | `kit-api-gateway` | `kit-infra-reviewer` |
| Continuous delivery: build once, promote by digest, environments, rollout and rollback | `kit-ci-pipelines`, `kit-devops` | `kit-delivery-pipelines` | `kit-devops-implementer`; `kit-orchestrator` |
| Dockerfile, Containerfile and Compose files | `kit-containers`, `kit-iac` | `kit-containers` | `kit-infra-reviewer` |
| GitHub Actions and Azure DevOps pipelines (security review) | `kit-ci-pipelines` (`.github/workflows/*.yml`, `.azuredevops/**`, `azure-pipelines*.yml`) | `kit-ci-review` | `kit-infra-reviewer` |
| Shell and PowerShell scripts | `kit-shell` | `kit-infra-review` | none |
| OpenTelemetry, Prometheus, Grafana, local observability stack | `kit-observability` | `kit-observability` | `kit-infra-reviewer` |
| Reverse proxies, load balancers, TLS, forwarded headers, WebSocket and SSE edge routing | `kit-edge-networking` (nginx, Caddy, Traefik), `kit-devops` | `kit-edge-networking` | `kit-infra-reviewer` |
| SSH access, `sshd_config` hardening, keys, bastions and server automation (remote-access feature) | none | `kit-remote-access` | `kit-infra-reviewer` |

Tool-specific skills ship as opt-in features that extend iac: `terraform`,
`bicep` (the Azure-native tool) and `remote-access`. Azure is the only cloud
provider; its detail lives in templates that load only when used.
The `kit-infra-reviewer` verifier lives in the iac bundle and judges
operator-produced plans and scans. The
`kit-devops-implementer` worker lives in the shared bundle, so CI and container
authoring is available in every profile through `kit-orchestrator`. The static contract reviewer
`kit-contract-iac-lint` lives in the backend bundle, so an iac-only composition
does not include it.

#### Delivery platform ownership

Each concern has one owner; other skills refer to it by name instead of
repeating it. A limit or cache belongs to the outermost layer that has the key
it needs.

| Concern | Owner | Not owned here |
| --- | --- | --- |
| Memoization, per-process TTL caches, Redis-compatible caches, invalidation, stampede control, HTTP cache semantics the application produces | `kit-caching` | CDN and proxy cache configuration |
| CDN and proxy caching, reverse proxies, load balancing, TLS, edge connection and address limits | `kit-edge-networking` | Consumer quotas, business limits |
| Consumers, keys, products, quotas, versions, gateway-level token validation, API policy as code | `kit-api-gateway` | Model gateways (`kit-llm-gateway`) |
| Per-user, per-tenant and cost-based rate limits and their shared counter store | `kit-fastapi-service` | Edge and gateway limits |
| Timeouts, retries with jitter, circuit breakers, bulkheads | `kit-python-service` (resilience reference) | Proxy retry policy (`kit-edge-networking`) |
| Build once, promote by digest, environments, approvals, OIDC deploy, rollout, rollback, DORA metrics | `kit-delivery-pipelines` | Workflow security review (`kit-ci-review`), SBOM and provenance (`kit-supply-chain`), release readiness (`kit-release`), alerts and SLOs (`kit-observability`) |
| Azure IaC tool choice and structure (Bicep, Terraform `azurerm`/`azapi`) | `kit-infra-review` (IaC selection reference) | Plan and what-if review (`kit-terraform-validation`, `kit-azure-validation`) |

### Optional workflows (workflows bundle)

| Technology or concern | Instruction (`applyTo`) | Skills | Roles |
| --- | --- | --- | --- |
| Change specifications (`**/scenario.md`) | `kit-spec` | `kit-spec-workflow` | none |
| Code-graph impact analysis | none | `kit-graph-analysis` | none |
| Duplication review | none | `kit-duplication-review` | none |
| Simplification review | none | `kit-simplify-review` | none |
| Whole-repository audit with ranked, evidenced findings | none | `kit-codebase-audit` | none |
| Measured modernization batches (Python versions, dependencies, packaging, syntax) | none | `kit-modernize` | none |

### AI applications (ai bundle)

| Technology or concern | Instruction (`applyTo`) | Skills | Roles |
| --- | --- | --- | --- |
| Azure OpenAI and Foundry model clients and managed prompts | `kit-ai-boundaries` (prompt, agent, LLM, `**/chat/**/*.py` and queue paths) | `kit-llm-client` | `kit-orchestrator` |
| Model gateways (Azure-only LiteLLM proxy) | `kit-ai-boundaries` | `kit-llm-gateway` | `kit-orchestrator` |
| LLM evaluation (golden datasets, judges, statistics, CI gates, sweeps) | `kit-llm-evaluation` (`**/evals/**`, `**/evaluation/**`) | `kit-llm-evaluation` | `kit-eval-reviewer` |
| Agent routing, tools, long-running jobs and budgets | `kit-agent-systems` (`**/agents.py`, `**/agent_jobs.py`, `**/agent_worker.py`, `**/agents/**/*.py`, `**/tools/**/*.py`), `kit-ai-boundaries` | `kit-agent-systems`, `kit-decision-calibration`, `kit-task-queue` | `kit-orchestrator` |
| LangGraph workflows | `kit-ai-boundaries` | `kit-langgraph` | `kit-orchestrator` |
| Retrieval pipelines | `kit-rag` (retrieval, embedding, vector and Cypher paths) | `kit-retrieval` | `kit-orchestrator` |
| Background task queues | `kit-ai-boundaries` | `kit-task-queue` | none |
| Server-to-client streaming | `kit-realtime` (stream, WebSocket, SSE paths) | `kit-server-streaming` | none |

The ai profile extends backend, so these build on the backend instructions and
roles; LLM experiment configuration uses the backend `kit-config` template.

### This repository (toolkit bundle)

| Technology or concern | Instruction (`applyTo`) | Skills |
| --- | --- | --- |
| APM bundles, catalog, profiles, adapters | `kit-authoring` (`.apm/**`, `packages/**`, `catalog.json`, `apm*.yml`, `.github/**`, `.claude/**`) | `kit-capability-authoring`, `kit-config-review` |
| Toolkit Python and tests | `kit-python` (`src/**/*.py`, `tests/**/*.py`) | none |
| Adopting a profile in a repository | none | `kit-apm-adopt` |
| Auditing owned APM output and drift | none | `kit-apm-audit` |

## Known gaps

The matrix has no dedicated capability for these; treat them as consumer-owned
or as candidates for new bundles: non-Python backends, mobile clients, document
and key-value data stores. Kubernetes, AKS, Gateway API and Helm are deliberately
excluded from current delivery. Future support requires a separately reviewed,
explicitly selected package, not dormant templates or an implicit dependency.
Azure is the only
supported cloud provider; another cloud needs its own IaC, delivery and gateway
capabilities, added behind the existing skills, and a deliberate update to
`tests/guards/test_azure_only.py` before use.

## Regenerate and verify

Run these from the repository root. They read source only.

```powershell
# Per-profile skill counts, body lines and description budgets
task verify -- source
# Include per-profile counts in JSON
uv run --locked python -m scripts.checks.source --json

# Instruction file patterns per bundle
Get-ChildItem packages\*\.apm\instructions\*.md, .apm\instructions\*.md |
  ForEach-Object { "{0}/{1}: {2}" -f $_.Directory.Parent.Parent.Name, $_.Name,
    (Select-String -Path $_.FullName -Pattern '^applyTo:' | Select-Object -First 1).Line }

# Skills and their one-line descriptions
Get-ChildItem packages\*\.apm\skills\*\SKILL.md, .apm\skills\*\SKILL.md |
  ForEach-Object { "{0}: {1}" -f $_.Directory.Name,
    (Select-String -Path $_.FullName -Pattern '^description:' | Select-Object -First 1).Line }

# Native roles per role asset
Get-ChildItem packages, .apm -Recurse -Filter agents.json |
  ForEach-Object { $_.Directory.Parent.Name + ": " +
    (((Get-Content $_.FullName -Raw | ConvertFrom-Json).roles | ForEach-Object id) -join ', ') }

# Linked references, assets and scripts per skill
uv run --locked python -m scripts.checks.resources --json

# Original inventory dispositions and resource reachability
uv run --locked python -m scripts.checks.coverage
```

To check generated profile manifests and exercise source-package APM delivery:

```powershell
task verify -- profiles
task apm:smoke
```

The smoke test does not certify dependency resolution of a released consumer
profile; see the [profile guide](profiles.md#other-checks-and-limits).

When updating this page, change a row only after the owning instruction, skill
or role exists in source, and keep the bundle-to-profile table consistent with
the catalog.
