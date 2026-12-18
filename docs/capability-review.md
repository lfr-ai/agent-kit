# Capability review and disposition

Where each requested capability topic is owned, which original capabilities
map to which owner, and what stays out of portable scope. This is a source and
tooling reference, not production or hosted-runtime certification. This
repository is a Python capability library with maintainer scripts;
consumer-specific controls belong in consumer tests. Adoption steps live in
[setup completeness](setup-completeness.md).

## Acceptance criteria

- Extend a canonical owner first. Add a skill only for a distinct task family
  that needs its own procedure, resources and tests.
- Every resource is reachable, relocatable, syntactically valid and useful for
  a named task. New behavior gets positive and negative tests.
- Catalog description, instruction and body budgets are fixed; shorten
  descriptions or split selections instead. Roles use the existing permission
  tiers. Provider detail belongs in task-loaded references.
- Keep credentials, local paths, private context and realistic secrets out of
  portable resources. Do not add dependencies, network calls or implicit
  third-party execution to illustrate a tool.
- Run source, resource, conventions, type, test and dependency gates, then the
  released APM smoke. Report unavailable native, model, database and hosted
  checks separately; a manifest or matching server name proves no runtime.

## Topic coverage and placement

The resource gate requires every canonical skill to link a reference and an
asset; `uv run --locked python -m scripts.checks.resources --json` reports the
census. Structure does not prove provider semantics.

| Requested family | Canonical owner | What is covered / what remains conditional |
| --- | --- | --- |
| SOLID, SRP, dependency injection, ports/adapters, DDD, DRY, KISS, YAGNI | [Hexagonal architecture](../packages/shared/.apm/skills/kit-hexagonal-architecture/SKILL.md), [domain model](../packages/backend/.apm/skills/kit-domain-model/SKILL.md), [refactoring](../packages/shared/.apm/skills/kit-refactor/SKILL.md) | Layer and adapter contracts, value records, invariants, fakes and safe simplification; not a layer for every function |
| Python naming, idioms, types, constants, docstrings, errors, logging, ordering | [Python service](../packages/backend/.apm/skills/kit-python-service/SKILL.md), [consistency](../packages/shared/.apm/skills/kit-consistency/SKILL.md), [documentation](../packages/shared/.apm/skills/kit-documentation/SKILL.md) | Idioms reference, opt-in redundant-default rule, docstring templates and static checkers; runtime behavior needs tests |
| FastAPI, DTOs, OpenAPI, status codes, middleware, API compatibility | [FastAPI service](../packages/backend/.apm/skills/kit-fastapi-service/SKILL.md), [API contracts](../packages/backend/.apm/skills/kit-api-contracts/SKILL.md) | App factory, lifespan, DI, middleware order, problem details, health; CORS and rate limiting only when exposed |
| Django settings, apps, migrations, middleware, deployment checks | [Django service](../packages/backend/.apm/skills/kit-django-service/SKILL.md) | Typed settings, `check --deploy`, health middleware, problem-JSON errors, release-job migrations; business models need consumer tests |
| Authentication and authorization | [API auth](../packages/backend/.apm/skills/kit-auth/SKILL.md), [client auth](../packages/frontend/.apm/skills/kit-client-auth/SKILL.md) | OIDC, JWT/JWKS validation, roles, 401/403; identity provider behavior needs consumer evidence |
| Black-box API testing | [API testing](../packages/backend/.apm/skills/kit-api-testing/SKILL.md) | Postman or Newman, Bruno, `.http` files, Schemathesis, contract tests against a running service |
| Python CLIs and SDK entry points | [CLI tool](../packages/backend/.apm/skills/kit-cli-tool/SKILL.md), [packaging](../packages/backend/.apm/skills/kit-python-package/SKILL.md) | Exit codes, JSON output, configuration precedence, CLI tests |
| Jinja, Polars, Pydantic, schemas, serialization | [Jinja](../packages/backend/.apm/skills/kit-jinja/SKILL.md), [Polars](../packages/backend/.apm/skills/kit-polars-v2/SKILL.md), [Pydantic](../packages/backend/.apm/skills/kit-pydantic-v2/SKILL.md) | Templates, negative examples and checkers |
| SQL, PostgreSQL, SQLite, migrations, ORM, persistence | [SQL persistence](../packages/backend/.apm/skills/kit-sql-persistence/SKILL.md), [migrations](../packages/backend/.apm/skills/kit-database-migrations/SKILL.md) | SQLAlchemy 2 repositories, unit of work, transactions, locking; a named database is not an installed driver |
| Neo4j and Cypher | [Graph database](../packages/backend/.apm/skills/kit-graph-database/SKILL.md) | Modeling, constraints, indexes, repositories; needs a consumer Neo4j instance |
| FAISS, RRF, LightRAG, RAG-Anything, corrective retrieval, LlamaIndex | [Retrieval](../packages/ai/.apm/skills/kit-retrieval/SKILL.md) | Chunking, fusion, metrics, ACL/deletion, bounded corrective loops, measured backend selection |
| LLM clients, managed prompts, gateways | [LLM client](../packages/ai/.apm/skills/kit-llm-client/SKILL.md), [LLM gateway](../packages/ai/.apm/skills/kit-llm-gateway/SKILL.md) | Typed provider boundaries, retry/deadline/cost limits, prompt versions, Azure OpenAI v1 SDK, LiteLLM proxy for Azure OpenAI and Foundry deployments; no model calls in tests |
| LLM evaluation and experiments | [LLM evaluation](../packages/ai/.apm/skills/kit-llm-evaluation/SKILL.md), [configuration](../packages/backend/.apm/skills/kit-config/SKILL.md) | Golden datasets, judges, statistics, CI gates, sweeps over model, `prompt_version`, `eval_dataset_version`, temperature and seed. Baselines reject mismatched dataset fingerprints and scorer versions. Optional Langfuse experiment mirroring and an input-only DSPy adapter; Hydra is for LLM experiments, not training. Role: `kit-eval-reviewer` under `kit-orchestrator` |
| Agent systems, LangGraph, durable workflows, subagent hierarchies | [Agent systems](../packages/ai/.apm/skills/kit-agent-systems/SKILL.md), [graph workflows](../packages/ai/.apm/skills/kit-langgraph/SKILL.md), [subagent delivery](../packages/shared/.apm/skills/kit-subagent-delivery/SKILL.md), [agent runtime](../packages/shared/.apm/skills/kit-agent-runtime/SKILL.md) | Tool guardrails, budgets, bounded state, owned paths, coordinator verification |
| SSE/WebSocket, async work, Redis, Celery, FIFO delivery | [Server streaming](../packages/ai/.apm/skills/kit-server-streaming/SKILL.md), [task queues](../packages/ai/.apm/skills/kit-task-queue/SKILL.md), [client realtime](../packages/frontend/.apm/skills/kit-client-realtime/SKILL.md) | Ordering, cancellation, backpressure, idempotency, retry; a transport label does not guarantee exactly-once |
| Configuration and `.env` examples | [Configuration](../packages/backend/.apm/skills/kit-config/SKILL.md), [repository setup](../packages/shared/.apm/skills/kit-repository-setup/SKILL.md) | Settings ownership, bounded experiment inputs; configuration must not execute arbitrary code |
| TDD, SDD, unit/property/integration/browser testing, tox, nox | [Test first](../packages/shared/.apm/skills/kit-test-first/SKILL.md), [specification workflow](../packages/workflows/.apm/skills/kit-spec-workflow/SKILL.md), [frontend testing](../packages/frontend/.apm/skills/kit-frontend-testing/SKILL.md) | Test tiers, layout checker, nox template, negative fixtures |
| React, design systems, build tooling, browser evidence | [Frontend features](../packages/frontend/.apm/skills/kit-react-feature/SKILL.md), [design system](../packages/frontend/.apm/skills/kit-design-system/SKILL.md), [frontend build](../packages/frontend/.apm/skills/kit-frontend-build/SKILL.md) | Tokens, Tailwind v4, shadcn/ui theming, Vite, Bun, bundle budgets |
| Shared names across backend and frontend | [Naming registry](../packages/coordination/.apm/skills/kit-naming-registry/SKILL.md) | One registry for routes, events, enum values, error codes |
| Azure, Terraform, containers, infrastructure review | [Infrastructure review](../packages/iac/.apm/skills/kit-infra-review/SKILL.md), [containers](../packages/iac/.apm/skills/kit-containers/SKILL.md), Azure/Terraform skills | Change worksheets, read-only `kit-infra-reviewer`, opt-in Trivy scan of an identified local image; plan evidence, not deployments |
| Reverse proxies, TLS, SSH, server access | [Edge networking](../packages/iac/.apm/skills/kit-edge-networking/SKILL.md), [remote access](../packages/remote-access/.apm/skills/kit-remote-access/SKILL.md) | nginx, Caddy, Traefik, forwarded headers, `sshd_config`, bastions; production access is operator-owned |
| Health, Prometheus, Grafana, traces, metrics, logs | [Observability](../packages/iac/.apm/skills/kit-observability/SKILL.md) | Redaction, cardinality, health semantics, local collector stack template |
| VS Code, MCP, Postman, browser, repository tools | [Editor](../packages/shared/.apm/skills/kit-editor/SKILL.md), [MCP integration](../packages/shared/.apm/skills/kit-mcp-integration/SKILL.md), [MCP adoption](mcp-adoption.md) | Native examples, consent, permissions, data boundaries, removal; examples inactive in portable bundles |
| CI, pre-commit, security, licensing, update bots, releases | [CI review](../packages/iac/.apm/skills/kit-ci-review/SKILL.md), [verification](../packages/shared/.apm/skills/kit-verify-change/SKILL.md), [supply chain](../packages/shared/.apm/skills/kit-supply-chain/SKILL.md), [secure code](../packages/shared/.apm/skills/kit-secure-code/SKILL.md), [release](../packages/shared/.apm/skills/kit-release/SKILL.md) | Gate catalog, lockfiles, pins, SBOMs, provenance, untrusted input; one update manager unless a gap justifies another |
| Whole-repository audit and modernization | [Codebase audit](../packages/workflows/.apm/skills/kit-codebase-audit/SKILL.md), [modernize](../packages/workflows/.apm/skills/kit-modernize/SKILL.md) | Ranked findings without fixes; measured, reversible upgrade batches |
| Knowledge, memory, Mermaid, handoffs, feedback loops, context, cost | [Project memory](../packages/shared/.apm/skills/kit-project-memory/SKILL.md), [context engineering](../packages/shared/.apm/skills/kit-context-engineering/SKILL.md), [feedback loop](../packages/shared/.apm/skills/kit-feedback-loop/SKILL.md), [onboarding](../packages/shared/.apm/skills/kit-context-onboarding/SKILL.md), [documentation](../packages/shared/.apm/skills/kit-documentation/SKILL.md) | Consumer-owned facts, decision and lesson records, handoffs, diagrams, bounded self-review |

## Exclusions and disposition

The [coverage manifest](../.agents/agentic-setup/coverage.json) owns each
original capability's replacement or exclusion. Compare an original checkout
with the recorded baseline (identities only, not secrets):

```powershell
uv run --locked python -m scripts.checks.coverage --source-root <original-checkout>
```

| Original surface | Owner | Difference |
| --- | --- | --- |
| agentic-setup selection | [Root catalog](../catalog.json) and coverage manifest | One selection schema |
| Reusable skills | Package `.apm/skills/` | Overlapping workflows consolidated |
| Scoped instructions | Package `.apm/instructions/` | Generated native rules with selected scope |
| Agents/subagents | Selected skill role assets | Shared bodies, per-host permissions |
| Static guard | Installed validation plus `.agents/guard/` facade | No duplicate guard implementation |
| Editor commands | Task wrappers and editor assets | No application commands or personal shortcuts |
| MCP | [Native manifests and package `apm.yml`](mcp-adoption.md) | Reviewed, optional startup, no committed credentials |
| Hooks | Advisory session health plus the `shared` Git guard | No universal shell sandbox |
| Project facts/knowledge | Consumer | Not copied |

Consolidations:

- OpenSpec maps to one lifecycle workflow; graph procedures to one
  impact/context workflow; Ponytail to original simplification/debt guidance.
  Attribution and licenses are kept; upstream bodies are not redistributed.
  The OpenSpec CLI and the GitNexus index are optional, operator-installed
  backends; neither is required or enabled by default.
- `kit-orchestrator` coordinates stack-specific workers instead of separate
  per-stack coordinators. Only selected-stack roles ship;
  [native permissions](editor.md#native-discovery-and-menu) keep workers hidden.
- Pydantic v2 and Polars 2 are backend-only and opt-in, outside domain Core.

Excluded from portable scope: Copier scaffolding, company pipeline IDs, medical
publication, application facts, migrations, deployment identities, license
policy and app DI/port/migration guards without a tested portable validator.
Terraform and Azure what-if reviewers never authorize apply. Identity mapping
is not resource depth; see the [acceptance plan](setup-completeness.md#1-acceptance-plan).

## Unverified runtime boundaries

Templates are tested offline with fakes. Langfuse, SDK compatibility, model quality,
Azure OpenAI, the LiteLLM proxy, Hydra composition, SQL and Neo4j, identity
providers, reverse proxies, SSH, Azure deployment and IDE prompts need consumer
evidence. Hosted protections are in the [operator checklist](github-setup.md).
Pins and research sources are in the [source register](sources.md).

## Research grounding

- [Agent Skills specification](https://agentskills.io/specification): progressive disclosure.
- [VS Code skills](https://code.visualstudio.com/docs/agent-customization/agent-skills): discovery and on-demand resources.
- [Langfuse prompt
  management](https://langfuse.com/docs/prompt-management/get-started),
  [versions](https://langfuse.com/docs/prompt-management/features/prompt-version-control),
  [masking](https://langfuse.com/docs/observability/features/masking).
- [Hydra](https://github.com/hydra-ecosystem/hydra) and [instantiation](https://hydra.cc/docs/advanced/instantiate_objects/overview/).
- [MCP security](https://modelcontextprotocol.io/docs/2025-11-25/tutorials/security/security_best_practices).
- [GitHub Actions security](https://docs.github.com/en/actions/reference/security/secure-use).
- [pytest good practices](https://docs.pytest.org/en/stable/explanation/goodpractices.html).
