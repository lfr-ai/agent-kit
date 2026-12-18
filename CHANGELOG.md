# Changelog

<!-- cspell:words Crossplane Pulumi -->

Notable changes, following [Keep a Changelog](https://keepachangelog.com/en/1.1.0/)
and [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## Unreleased

### Added

- **Remote-state guard:** the shared `git-guard` hook, delivered to every
  profile, now denies SSH and remote sessions, Azure/Azure DevOps/Terraform/azd/
  Kubernetes/Helm changes and credential reads, container registry pushes,
  package publication, `glab`/`tea`/`hub` writes, mutating non-loopback HTTP
  requests and GitHub, GitLab and Azure DevOps MCP write tools. Claude deny
  rules and VS Code terminal approvals natively cover the usual spellings of
  the shell rules from `scripts/checks/native.py`, with cross-host parity
  tests; the hook stays authoritative. Reads stay available on every host:
  `az … list`/`show`/`query`, GET-only `az rest` and `az devops invoke`,
  `gh api` GET, `gh search`, `gh auth status`, `gh workflow view`, and local
  `ssh-add -l`/`ssh-keygen -l`; `gh … --jq`/`--template` filters without a
  shell separator are no longer denied.
  The `github-readonly` and `encoded-payload` rules now scan in linear time
  (a 60 KB `pwsh`/`gh api` command took 4–16 s, past the 10 s hook timeout
  that Copilot treats as allow).
- **Final-answer guard:** `scripts/answer_guard.py` sends a turn back when its
  Copilot Autopilot `task_complete` summary or Claude Stop message lacks the
  `tldr;` handoff or points to an answer "above" or "below", because hosts
  collapse earlier turn text. Registered through
  `.github/hooks/answer-guard.json` and the Claude `Stop` hook, pinned by the
  native contract; AGENTS.md and the consumer template now require a
  self-contained last message.
- **Executable starter options:** opt-in PostgreSQL, Redis rate limiting,
  Entra bearer validation and internal text generation with typed application
  settings, selected dependency lifecycles and local service profiles.
  Structured request logging replaces raw Uvicorn access URLs. Application
  setup and startup no longer require APM installation. PostgreSQL supports
  explicit user-assigned managed identity without ambient CLI credentials.
- **Starter delivery:** API projects require an explicit reviewed toolkit
  commit for runtime and reusable workflow references. Optional development
  IaC uses immutable Terraform module references or offline Bicep vendoring
  with provenance, plus a manual image-digest deployment workflow. Choosing
  no IaC emits no cloud deployment scaffold. Caller-owned nonsecret settings
  and Key Vault references configure selected services; existing action groups
  support operator-configured Teams receivers without exposing webhook URLs.
  Azure-deployed API starters export traces to Application
  Insights through a trace-only Azure Monitor exporter as the runtime
  managed identity; log export stays off so only sanitized console logs reach
  Log Analytics, and local runs import no Azure SDK.
- **Azure bootstrap:** `packages/delivery/scripts/bootstrap_azure.py` produces an offline plan from
  explicit tenant, subscription and reviewed OIDC claims. Operator-only apply
  verifies the target before creating an owned resource group, managed identity,
  federated credential and RG-scoped Reader assignment. Opt-in
  `--access deploy` instead grants Contributor and a Role Based Access Control
  Administrator assignment whose condition allows only the templates'
  data-plane roles for service principals.
- **Private networking and least privilege:** an opt-in network composition
  provides a spoke virtual network, delegated apps subnet, private-endpoint
  subnet, NSGs and optional private DNS zones. Container Apps environments
  accept a private endpoint, and staging and production require it or an
  internal environment; public exposure needs an operator-owned edge WAF or
  gateway. Storage grants the runtime
  identity Blob Data Contributor. The identity and network guide documents
  every identity, role ID, private endpoint and stage gate, and a test keeps it
  in sync with the templates.
- **Blob storage:** the Storage account composition is complete and registered
  in the delivery catalog, with Entra-only access and production private
  networking, retention, diagnostics and deletion protection.
- **Entra sign-in and custom domains:** Container Apps can enable Entra built-in
  authentication (secretless API or browser sign-in, callback URL output) and
  bind a public custom domain natively with a managed certificate and DNS
  record outputs, in Bicep and Terraform. Front Door is not part of the
  default path.
- **Post-deploy health check:** the GitHub and Azure Pipelines deploy paths take
  an optional HTTPS health URL and fail the deployment unless it answers `2xx`.
- **Document database:** an opt-in Cosmos DB for NoSQL composition in Bicep and
  Terraform with Entra-only access, an optional database, containers and
  Built-in Data Contributor assignment; serverless in dev/test, while
  production adds autoscale, zone redundancy, continuous backup, a private
  endpoint, diagnostics and a deletion lock.
- **PostgreSQL extensions:** an optional `extensions` input allow-lists server
  extensions such as `vector` and `age` in both Bicep and Terraform.
- **Starter debugging:** generated API projects include one VS Code `API` launch
  that runs the same Uvicorn command as the generated project's `task start`,
  under debugpy.
- **Azure-native selection guide:** infrastructure review and retrieval skills
  prefer managed, Entra-only Azure services (AI Search hybrid ranking with RRF,
  Storage without shared keys, Managed Redis) before self-hosted software.
- **Faster development loop:** `task check` fixes formatting and lint, type
  checks, checks imports and runs unit and property tests except `slow`
  whole-catalog guards (215 s instead of 664 s on a 4-core laptop). Repository-wide,
  network and Docker hooks moved from pre-commit to pre-push; local hooks reuse
  the locked environment without syncing; CI runs both stages and `task verify`
  and verifies branches once through pull requests. Generated API projects gain
  `task check`; the exported pre-commit template runs unit tests and pin checks
  at pre-push.
- **Capability selection:** internal Python library workflows resolve catalog
  profiles and optional skill allowlists for maintainer tooling. Consumers
  install a generated APM profile meta-package; no Agent Kit executable is
  required.
- **Infrastructure packages:** optional `terraform`, `bicep` and `remote-access`
  profiles let projects install only the tools they use.
- **Expanded guidance:** skills, instructions, prompts and templates for backend
  APIs, authentication, databases, frontend design and identity, LLM evaluation
  and agents, infrastructure, and cross-stack contracts.
- **Shared workflows:** project memory, handoffs, feedback loops, specification
  work, codebase audits and modernization. Coordinator roles can use workers
  from optional packages without requiring them in every installation.
- **Kit improvements:** `/kit-improve` helps correct reusable guidance at its
  source instead of maintaining local copies.
- **Convention and context guards:** the Python checker's default `acronym-case`
  rule requires uppercase acronyms in class and type alias names (`LLMClient`,
  `SQLAlchemyUnitOfWork`); template classes are renamed without aliases. Repository
  tests require unique "Use when" skill descriptions, and CI checks pull request
  commit messages with `cz check`. Coordinators and `kit-debug` hand the final
  diff to `kit-code-reviewer` for a second pass.
- **Skill evaluations:** synthetic cases and a result checker distinguish
  complete observations from missing evidence. Model runs remain explicit;
  evaluations never publish changes automatically.
- **Hooks and MCP through APM:** `shared` ships an always-on Git-guard hook
  (Git read-only outside the kit checkout, no hook bypass, no push) and each
  package declares its reviewed MCP servers in `apm.yml`. `task verify -- source`
  validates these declarations against closed schemas and the policy allow list.
- **Git guard resource:** a Git policy for the existing tool guard, now delivered
  as the `shared` hook. A kit-checkout exception is scoped by `AGENT_KIT_DIR`.
- **Developer setup:** dedicated tool configuration, Task and VS Code templates,
  a pinned dev container, and unit, property and integration test tiers with a
  90% branch-coverage gate.
- **Checkout discovery:** Task, workspace terminals and dev-container sessions
  receive `AGENT_KIT_DIR`. Windows bootstrap registers the clone for future
  sessions; `task checkout:register` refreshes a moved clone.
- **Release tasks:** `task version:preview`, `task version:prepare` and
  `task release:build` simplify versioning and artifact checks.
  `task release:publish TAG=vX.Y.Z` requires operator confirmation and an
  existing draft. Changelog entries remain manually curated.
- **Verification:** template parsing, resource completeness, context budgets,
  Python conventions, architecture and native-delivery checks.
  `uv run --locked --no-sync tox` runs the isolated tox environments.
- **Edit feedback hook:** an advisory `PostToolUse` hook for Copilot and Claude
  returns ruff and convention findings for each edited Python file, so agents
  fix them in the same turn. It never blocks; `task verify` remains the gate.
- **Hosted integrations:** Codecov OIDC uploads, CodeRabbit configuration,
  CodeQL, OpenSSF Scorecard and reviewed draft releases with checksums and
  attestations. Apps, rulesets and environment protections need separate
  operator activation.
- **Consumer resources:** adoption, knowledge, runtime certification and
  opt-in MCP templates with explicit trust and removal guidance.

### Changed

- **Read-only Git for agents everywhere:** `git-guard.policy` drops the
  `AGENT_KIT_DIR` Git-write exception, so staging, commits, stash, branches,
  switch, restore, fetch, pull, push, merges and history changes are denied in
  every checkout, consumers and the kit alike. `AGENT_KIT_DIR` now only lets
  maintainers edit the guard sources. This repository registers the guard at
  project scope in `.github/hooks/git-guard.json` and the Claude `PreToolUse`
  hook. Claude and VS Code native rules also deny or prompt the common
  spellings of Git and GitHub mutations; the hook stays authoritative. Agents
  hand back the diff and exact operator commands.
- **Aligned Claude and Copilot rules:** VS Code terminal prompts now use the
  guard's own Git and `gh` inspection expressions, so they prompt for exactly
  what the hook denies and leave `git --no-pager log` and `gh repo view` alone.
  Claude's maintained deny list adds `git config`, `init`, `remote`,
  `submodule`, `bisect`, `reflog` and `gh repo create`/`fork`/`clone`,
  `pr checkout`/`update-branch`, `extension` and `gist`, and no longer refuses
  read-only `git log --grep push`. Tests check that the guard, Claude and VS
  Code agree and that the VS Code expressions equal the policy. Copilot hooks set
  explicit timeouts that match Claude's, and the opt-in Copilot `tool_guard`
  template now fails closed like the Claude one.
- **Optional GitNexus and OpenSpec:** documented as strictly opt-in,
  operator-installed backends for `kit-graph-analysis` (GitNexus, PolyForm
  Noncommercial; index with `gitnexus analyze --index-only`) and
  `kit-spec-workflow` (OpenSpec, MIT). Nothing is enabled, installed or required
  by default, and the inactive GitNexus MCP examples stay identical for Claude
  Code and Copilot.
- **Faster PR feedback:** `main-checks.json` no longer requires an up-to-date
  branch, so one merge no longer restarts CI on every open PR. Every PR still
  runs the full OS and Python matrix in parallel before merge, and a daily run
  tests `main` after auto-merges. The Windows PowerShell registration test
  allows 120 s.
- **Split `main` rulesets:** `main.json` keeps review rules and the admin
  pull-request bypass; the new `main-checks.json` holds checks, CodeQL and
  history rules with no bypass, so admin merges still wait for green checks.
- **Rate-limit reset:** the in-memory store no longer reports `t=61` for a
  60-second window at large monotonic clock values.

- **Split CI identities (breaking):** deployment and image push use separate
  least-privilege identities everywhere. GitHub environments set
  `AZURE_DEPLOY_CLIENT_ID` and `AZURE_IMAGE_CLIENT_ID` (emitted by
  `bootstrap_azure.py --purpose deploy|image --emit github`) instead of
  `AZURE_CLIENT_ID`. Azure DevOps service connections default to
  `azure-deploy-<env>` and `azure-image-<env>`; the `serviceConnection`
  template parameter takes an `{environment}` pattern so organizations can apply
  their own naming standard. AcrPush moves from the deploy identity to the
  optional `imagePushPrincipalId` / `image_push_principal_id`.
- **Bicep floor:** IaC tests fail, rather than skip, when the installed Bicep is
  older than 0.49.2.
- **Tool pins** (14-day cooldown): `apm-cli` 0.35.1, uv 0.13.8 and
  `uv_build==0.13.8`, Bun 1.4.4, Terraform 1.17.2 across CI, the dev container,
  delivery defaults and starter templates. Renovate presets now use the same
  14-day release-age gate.
- **Azure-only cloud scope:** AWS, Google Cloud, OpenTofu, Pulumi, CDK,
  CloudFormation and Crossplane guidance, templates and blueprints are removed.
  IaC is Bicep or Terraform `azurerm`/`azapi`; the runtime accepts only
  `azure/`, `azure_ai/` and `openai/` model routes. The `test_azure_only` guard
  rejects new non-Azure provider content.
- **Azure OpenAI SDK:** the runtime `ai` extra calls the Azure OpenAI v1 endpoint
  through the official `openai` SDK instead of LiteLLM, which removes boto3,
  tokenizers and other non-Azure SDKs from the lock. `LiteLLMTextGenerator` and
  `create_litellm_embedder` are now `AzureOpenAITextGenerator` and
  `create_azure_openai_embedder`. The `kit-llm-client` template uses the same
  SDK, and the `kit-llm-gateway` proxy accepts only Azure routes (Ollama removed).
- **Runtime names:** public `platform_kit_runtime.ai` names and internal adapters
  use uppercase acronyms (`AIError`, `AIMessage`, `EntraJWTValidator`) before the
  first release; enum values and wire formats are unchanged.
- **Smaller agent picker:** the main roster is `kit-orchestrator` and
  `kit-debug`. `kit-tdd`, `kit-fullstack`,
  `kit-frontend` and `kit-ai-engineer` were folded into `kit-orchestrator` and
  its workers; `kit-refactor` is now a worker. The `readonly` tier is removed, so
  every role can inspect history, diffs and offline checks.
- **Fewer worker roles:** `kit-plan-architect` merged into `kit-planner`,
  `kit-solid-review` into `kit-code-reviewer` and `kit-modernization` into
  `kit-deep-thinking`. The repository-only, shell-less `kit-reviewer` is removed;
  use `kit-code-reviewer` or the `kit-review-change` prompt instead.
- **Consumer tooling:** exported type gates use ty. Optional JavaScript MCP
  examples use Bun explicitly and still require review before activation.
- **Migration required:** Terraform, Bicep and remote-access capabilities moved
  out of `iac`. Add `--feature terraform`, `--feature bicep` or
  `--feature remote-access`, or install the matching package, to retain them.
- **IaC selection:** `kit-iac-selection` is now part of `kit-infra-review`.
- **Lower context load:** duplicate instructions are consolidated and skill
  descriptions are shorter. Existing catalog budgets are unchanged.
- **APM delivery:** on-demand skill trees are excluded from application context
  scans. Smoke tests cover every portable package in budget-compliant selections.
- **Role models:** native roles inherit the caller's model instead of pinning
  models that a host may not provide.
- **Solo-maintainer reviews:** the committed default-branch review ruleset
  permits an admin bypass through pull requests only; checks have no bypass. Applying it remains an operator step.
- **Build backend:** both Python packages build with uv's dependency-free
  `uv_build` backend, pinned with the CI uv, instead of Hatchling plus a
  five-package build constraint. The root sdist now ships only its package
  source, `pyproject.toml` and license, not the whole checkout. The root package
  is marked `Private :: Do Not Upload` so PyPI refuses it.
- **Experiment configuration:** typed templates use one schema for versioned
  LLM evaluation sweeps, including model, prompt, dataset, temperature and seed.
- **Maintainer module layout:** module names no longer repeat their layer's
  role. Adapters live in `infrastructure/apm.py`, `catalog.py` and `output.py`;
  `application/services/` is flattened into `application/`; the unused catalog
  port is removed; and the runtime model adapter is `infrastructure/azure_openai.py`.
  `core/primitives.py` now owns source primitive file names and each native
  runtime's agent and prompt locations.

### Fixed

- **Storage teardown:** the production Terraform deletion lock is removed
  before its managed child resources, with an offline dependency-graph regression.
- **Runtime input validation:** identity origins reject port 0 and host
  characters outside hostnames or bracketed IPv6; AI `api_base` rejects an empty
  query or fragment marker.
- **Standalone scripts:** complete PEP 723 metadata declares empty dependency
  lists. Script process-boundary tests use subprocess timeouts that clean up
  child processes.
- **Windows reliability:** bounded retries handle transient publication locks
  without overwriting outputs. APM output no longer depends on console encoding.
- **Launcher isolation:** APM smoke uses the toolkit launcher beside the active
  interpreter, not an unrelated executable on `PATH`.
- **Source inventory:** Git internals, installed dependencies, tool caches and
  bytecode no longer pollute composition.
- **Provenance:** noncanonical paths and unowned native prompt files are
  rejected without weakening hash or ownership checks.
- **Validation:** Markdown link checks no longer mistake Python expressions for
  links; OpenAPI path maps, recorded streams and portable templates reject
  invalid input more consistently.
- **Type coverage:** scripts, guard code and portable Python assets are included
  in type checks rather than silently skipped.
- **Markdown comments:** portable memory, handoff and debt checkers recognize
  the `--!>` closing form.
- **Edge templates:** nginx, Caddy and Traefik start HSTS at 300 seconds to match
  the documented staged rollout.
- **Dependency review:** pull-request checks use the required base/head diff;
  merge-group verification stays in the main CI matrix.

### Security

- **Dependency fix:** GitPython 3.2.1 resolves CVE-2026-114145.
- **Dependency fix:** filelock 4.3.0 resolves the 30 GitHub advisories
  against 4.2.11, including GHSA-386w-3w6q-9c53.
- **Supply-chain checks:** bootstrap audits locks before full installation.
  Dependency audits, license checks and immutable tool pins are enforced by
  the repository gates; version updates have a 14-day cooldown.
- **Agent safeguards:** native permission rules cover package installation and
  publication. Optional guards remain defense in depth, not a sandbox.
- **Private reporting:** public issue intake directs security reports to the
  private advisory channel.

## 0.1.0 - Unreleased

Not yet tagged or published; replace `Unreleased` with the release date when
the operator publishes it.

### Added

- Original APM-first capability bundles, strict policy, profile composition,
  provenance verification, native repository adapters, and quality gates.
