# Decisions

## 2026-12-14: Pull-request delivery is an operator loop, not an agent action

- Commit, push, open, check, repair and squash merge run through the shared
  `kit-repository-setup` helper `pr_delivery.py`, exposed as one resumable
  `task pr` plus the read-only `task pr -- status` preflight, and as editor tasks,
  here and in starter projects. One source serves both. Separate
  publish/checks/repair/merge targets were removed: every step is idempotent,
  so rerunning `task pr` resumes.
- Every remote step asks on an interactive terminal; the merge pins the checked
  head. Repairs run in a supervised `copilot -i` session that only edits files.
- Checks settle before a merge: after a green watch the loop waits for late
  registrations such as CodeQL, and a failed checks query stops instead of
  counting as pending. A rerun after the merge finishes locally (switch, pull,
  delete the branch) and never republishes merged commits.
- The shared tool guard denies agents the helper and `task pr`, keeping Git
  and gh writes with the operator.
- Evidence: `tests/guards/test_shared_pr_delivery.py`, the
  `pull-request-delivery` guard tests, and the
  [delivery reference](../packages/shared/.apm/skills/kit-repository-setup/references/pull-request-delivery.md).

## 2026-12-14: Real decisions require interactive input

- Default new Copilot workspace sessions to interactive mode and explicitly
  disable auto-reply, without changing tool approvals. Existing Autopilot
  sessions require an operator mode switch; package installation cannot do it.
- Put portable question handling in shared safety guidance, inherited by every
  catalog profile. Workers return decisions to the coordinator. Host-generated
  unavailable replies are unanswered, never consent or acceptance criteria.
- The native gate checks interactive defaults in all three editor settings
  sources; checking only the repository settings missed consumer-template drift.
- A gate is drift protection only while it is green: `7f9340ac` changed the
  expected answer-guard launcher without the registration, so `native` failed on
  every run. The `native-contract` pre-commit hook now runs the gate on every
  commit (a `files` filter misses deletions and imports), and findings name the file.
- Evidence and sources: [interaction review](../docs/sources.md#user-interaction-review-2026-12-14)
  and [live acceptance procedure](../docs/editor.md#questions-immediately-answer-themselves).
  File and packaging checks do not certify a live question UI.

## 2026-11-23: Azure is the only cloud provider

- Bicep (primary) and Terraform `azurerm`/`azapi` are the only IaC paths.
  Other clouds' guidance, blueprints and workflows were removed, along with
  multi-cloud IaC tools. Kubernetes (AKS), Helm, GitHub Actions and Azure
  DevOps stay.
- The runtime accepts only `azure/`, `azure_ai/` and `openai/` model routes.
  They all call the Azure OpenAI / Foundry v1 API through the official
  `openai` SDK, which replaced LiteLLM, so no non-Azure SDK remains in the lock.
- Defensive mentions stay, such as credential-path deny lists and the
  provider-lock write guard; each one is an explicit, still-used exemption.
- Adding a cloud means adding IaC, delivery and gateway capabilities, plus a
  deliberate change to the guard.
- Evidence: the [Azure-only guard](../tests/guards/test_azure_only.py)
  scans the whole checkout, including generated output.

## 2026-11-23: uv_build builds both Python packages

- Both packages pin `uv_build==0.13.8`, the backend the CI uv bundles. It has
  no dependencies, so `build-constraint-dependencies` and the lock's
  `[manifest] build-constraints` were removed.
- Hatchling packed the whole checkout into the root sdist (2,176 entries,
  including tests, `.github`, `.claude`, `memories` and `.secrets.baseline`).
  uv_build ships only the module, `pyproject.toml`, `pyproject.toml.orig` and
  declared files (57 entries).
- The root package is a maintainer asset, not a PyPI product. A
  `Private :: Do Not Upload` classifier replaces its index-only keywords,
  classifiers and README description. The runtime keeps full index metadata.
- The release checker requires the exact source bytes in `pyproject.toml.orig`
  and a rewrite that parses equal, and accepts only empty wheel directory
  entries that hold checked files.
- Evidence: `task release:build`,
  [release checks](../tests/guards/test_release_checks.py) and the
  offline [runtime package test](../tests/integration/runtime/test_package.py).

## 2026-11-12: Tiered development loop

- Edit: advisory file-scoped Ruff hook. Iterate: `task check` or one test.
  Commit: file-scoped hooks. Handoff and CI: `task verify` (coverage runs here,
  not locally).
- 2026 update: the pre-push stage (all static gates plus a jscpd report with no
  threshold) was removed. It made every push take minutes on a Defender-scanned
  OneDrive checkout while duplicating the CI verify matrix, and jscpd could
  never fail. Run `task verify -- static` or `bun run --bun jscpd` on demand.
- jscpd: `.jscpd.json` mirrors master-worktree's settings (threshold 3, minLines 8,
  same ignore set; `skipBlocks` omitted because jscpd 5.4 rejects it). It runs in CI
  only, never as a commit hook: the scan is repository-wide (about 10 s here,
  longer in large repos), while commit hooks stay file-scoped. Generated
  projects run the digest-pinned `ghcr.io/kucherenko/jscpd` image in `task ci`,
  since Python-only runners have no Bun and package runners are banned.
  Extracting shared infra-test guards cut duplication from 3.86% to 2.84%; fix
  duplication by extraction, not by raising the threshold.
- prek, testmon and a PR-only reduced matrix were considered and deferred: they
  add tools or governance surface without measured need.
- Measured on a 4-core laptop: unit and property took 664 s; `slow` on four
  whole-catalog guard modules (70% of guard time, 4% of guard tests) brings
  `task check` tests to 215 s. Verify and CI still run them.
- Hooks use `uv run --locked --no-sync` (each sync check costs 0.3-1 s and a
  commit must not install); only `dependency-licenses` syncs, after the audit.
- CI `push` covers `main` only; branches verify once through `pull_request`.

## 2026-11-11: Tool configuration stays in dedicated files

- `ruff.toml`, `ty.toml`, `pytest.ini`, `.coveragerc`, `.cz.toml`,
  `.importlinter` and `tox.ini` stay separate, by owner decision. `pyproject.toml`
  holds packaging, dependencies, uv and the build backend only.
- Do not merge tool sections into `pyproject.toml` or delete these files. A
  consolidation attempt was reverted at the owner's request.

## 2026-11-11: Azure-native services first; repository azapi modules before AVM

- On Azure, guidance and application compositions should prefer managed services with Entra-only
  auth (no shared keys or local auth) before self-hosted software: Key Vault
  references, Storage without shared keys, Cosmos DB NoSQL with data-plane
  RBAC, Managed Redis, Service Bus, App Configuration, Monitor/OpenTelemetry,
  AI Search hybrid ranking and Foundry. Container Apps stays the default
  compute; AKS needs a named trigger such as operators, GPUs or a mesh.
- Cosmos DB Gremlin is not provided: its client quickstarts connect with account
  keys. Graphs use NoSQL adjacency or PostgreSQL with
  Apache AGE until evidence justifies a dedicated graph database.
- Delivery modules stay hand-written azapi bodies so Bicep and Terraform send
  the same ARM request and are tested offline without restated defaults. Azure
  Verified Modules, pinned by Renovate, cover resources the kit does not ship.
- These are selection preferences, not a claim that Copier wires every service.
  The selection table is
  [azure-native-services.md](../packages/iac/.apm/skills/kit-infra-review/references/azure-native-services.md).
  Delivery includes an opt-in general blob storage composition; Cosmos DB,
  Service Bus and App Configuration are not provided as compositions.
- Evidence: [delivery inventory](../packages/delivery/README.md),
  [Azure target guidance](../packages/iac/.apm/skills/kit-delivery-pipelines/references/azure-targets.md)
  and the offline `tests/integration/delivery` module tests.

## 2026-11-06: Lean always-on context; reviewed second pass; checked acronyms

- Stale native profile projections and contradictory reviewer contracts reached
  the gates because agent-facing text duplicated policy and no step required an
  independent review after `task verify`.
- AGENTS.md stays language-neutral; Python rules live once in the path-scoped
  `kit-python` instruction. Growth moves to on-demand skills, not instructions.
- After `task verify`, the read-only `kit-code-reviewer` reviews the diff; read-only
  roles may run focused offline checks but never edit or delegate.
- Every skill description starts with "Use when" and every role description with
  "Use"; descriptions are unique, because they are the routing surface.
- PEP 8 CapWords acronyms are uppercase (`SMTPFactory`); the checker's default
  `acronym-case` rule covers class and type alias names, excluding Id/Db/Io/Os.
- The repository registers the shared git guard at project scope for Copilot
  and Claude; Git is read-only for agents here too, and `AGENT_KIT_DIR` only
  lets maintainers edit the guard sources.
- Evidence: [context budget tests](../tests/guards/test_context_budget.py),
  [convention tests](../tests/guards/test_convention_asset.py) and
  `task verify -- profiles`.

## 2026-11-06: Docstrings are proportional; Raises lists only what the body raises

- Reviews kept accepting multi-line Args/Returns on single-input delegators and
  `Raises:` entries that only propagate from callees, because policy text said
  propagated entries were legitimate and the gate checked only missing raises.
- Google §3.8.3, PEP 257 and pydoclint DOC501/DOC502 agree: omit sections the
  signature already conveys; document direct raises, `from` translations and
  re-raises. Ruff DOC501/DOC502 stay off (preview, name-only, no factory or
  contract awareness); the conventions checker owns `docstring-raises-extra`,
  `docstring-one-line` and `docstring-class-sections`.
- Protocol, abstract and stub contracts keep their `Raises:`. Mention an
  essential propagated failure in prose, or raise it in the public method.
- Evidence: [docstring contract tests](../tests/guards/test_docstring_contract.py)
  and `task verify -- conventions` over source, scripts, packages and templates.

## 2026-11-03: Native refresh validates everything but writes only changes

- Replacing an identical attested agent file failed with Windows access denied
  during an explicit refresh. Ownership checks still passed after rollback.
- Keep full path, hash and collision validation before comparing bytes. Refresh
  only changed files and ledger bytes; rollback only the affected paths.
  Do not weaken permissions or add retries to rewrite unchanged output.
- Evidence: two regression cases failed before the repair; all 110
  [projection and rollback tests](../tests/guards/test_native_projection.py)
  passed afterward, followed by a successful explicit refresh.

## 2026-10-20: One uv, parallel CI jobs and an aggregate required check

- `tox-uv` installed a second uv (0.13.x) into the project environment, which
  shadowed the system uv inside `uv run` while CI pinned another release.
  Use `tox-uv-bare` so tox, pre-commit and the CLI share the uv on PATH; the
  lockfile is checked with both the minimum (`required-version`) and CI uv.
- CI runs `verify`, `precommit` and `smoke` as parallel jobs with explicit
  timeouts. `Required toolkit checks` must need every other job, so a new job
  cannot fail without blocking merges; governance tests enforce both rules.
- The squash-commit title check lives in its own workflow so the `edited`
  trigger re-checks a retitled pull request without rerunning the CI matrix; the
  ruleset requires `Conventional pull request title` as a second status. That
  status is an `always()` summary of the audit and title jobs, because a
  required check whose job is skipped after a failed dependency would pass.
- Evidence: [CI workflow](../.github/workflows/toolkit-ci.yml),
  [PR title workflow](../.github/workflows/toolkit-pr-title.yml),
  [governance regressions](../tests/guards/test_governance.py) and
  [toolchain alignment tests](../tests/guards/test_devcontainer.py).

## 2026-10-19: Keep capability resources out of application placement

- APM 0.33.0's optimizer treated skill templates and generated copies as app files,
  repeatedly resolving Windows paths and inserting AGENTS context into skill assets.
  Compose explicit compilation exclusions for the three skill trees, without
  excluding their native installation or changing context/time budgets.
- APM's lifecycle lock is user-wide and based on the home directory. Synthetic
  smoke fixtures isolate HOME, USERPROFILE and APM_HOME; APM_HOME alone does not
  isolate that lock. Concurrent coverage runs also need distinct data-file paths.
- Evidence: [resource regression tests](../tests/guards/test_capability_resources.py),
  [actual smoke boundary](../scripts/apm_smoke.py), and
  [verified native configuration](../docs/sources.md).

## 2026-10-19: Identity coverage is not resource-depth evidence

- A retained skill name could pass the old completeness check after its
  task-specific reference disappeared. Require reachable references/assets
  separately and record implemented script replacements as real contained paths.
- Preserve short discovery metadata and unchanged context budgets; put extensive
  task-specific gates and examples in on-demand resources, not adapter policy.
- Native MCP examples remain inactive and host-shaped. Matching server names
  alone does not establish command, endpoint, transport or tool equivalence.
- Evidence: [coverage regressions](../tests/guards/test_capability_coverage.py),
  [resource regressions](../tests/guards/test_capability_resources.py),
  and the [acceptance walkthrough](../docs/setup-completeness.md).

## 2026-10-10: Hexagonal Architecture is the canonical label

- Describe the toolkit as Hexagonal Architecture (Ports and Adapters), with a
  layered application core; Clean Architecture is a related synthesis sharing
  inward dependency inversion, not an opposing architecture.
- Entity classes, separate inbound Protocols, Unit of Work abstractions, and
  exact layer folders are optional design choices. Policies may be functions
  or data structures; Pydantic/config coupling is an explicit isolation trade-off.
- The skill ID changed without altering selection behavior, dependency rules,
  permissions, or runtime choices.
- Evidence: [architecture glossary](../.agents/knowledge-base/architecture.md),
  session selection regressions, and APM smoke.

## 2026-10-09: Pydantic v2 and Polars 2 stay backend opt-in

- Add version-specific procedures/resources to the backend bundle, with narrow
  matching instructions. Keep Pydantic boundary schemas and Polars frames out of
  domain Core. Test copied templates statically; do not make either library a
  production dependency of the toolkit just to validate examples.
- Evidence: backend profile/session composition and
  `tests/guards/test_data_library_capabilities.py`; official [Pydantic](../docs/sources.md)
  and [Polars](../docs/sources.md) documentation.

## 2026-10-09: Explicit session allowlists, not global runtime switches

- Keep project selection unchanged; `compose --skill` selects procedures for a
  narrow workspace while retaining project instructions/policy and omitting
  native role projections. Missing linked skills fail rather than auto-expand.
- Inspect `.apm/selection.json` for actual delivered IDs and character footprint;
  it is integrity-hashed evidence, not a token/billing estimate or tool sandbox.
- Evidence: [session selection tests](../tests/unit/application/test_session_selection.py),
  [runtime context procedure](../packages/shared/.apm/skills/kit-agent-runtime/references/context.md),
  and `task apm:smoke -- --session`.

## 2026-10-08: Canonical APM source, selected delivery

- APM-first authoring; plugins are optional future exports, not another authored tree.
- Compose selected bundles before vendor discovery; default guidance remains small.
- Separate provider-native metadata from portable workflows.
- Keep legal/provenance review and hosting publication operator-owned.
- Evidence: [catalog](../catalog.json), [policy](../docs/policy.md),
  [architecture](../.agents/knowledge-base/architecture.md).

## 2026-10-08: Advisory hook instead of an incomplete shell filter

- The session hook reports context-entry health only.
- A proposed all-denying tool-hook stub was removed rather than shipped as safety.
- Native approval modes and managed controls remain the authorization boundary.
- Evidence: [native compatibility](../docs/compatibility.md) and session-context tests.

## 2026-10-09: Explicit publication metadata

- The repository coordinate, code owners, and private reporting contacts are
  declared in `.github/maintainers.json` and checked for consistency.
- Release artifacts require exact inventory, licenses, provenance, and checksums.
- Evidence: [governance](../GOVERNANCE.md), [release process](../docs/releasing.md),
  and their negative contract tests.

## 2026-10-09: Completeness is an inventory contract, not a small pilot claim

- The eight-skill starting point was not a complete replacement for the original
  setup. Reusable procedures now have explicit replacements; specialized private
  policy and provider authorization remain consumer-owned.
- Keep one root catalog; agentic-setup indexes it, assets remain skill-contained,
  and guard facades call the canonical implementation.
- Render shared role bodies with native permissions rather than copying one
  provider's frontmatter to another.
- Evidence: [exclusions and
  disposition](../docs/capability-review.md#exclusions-and-disposition) and its
  coverage/native tests.

## 2026-10-26: One kit, installed once, improved at its source

- Reusable guidance lives only in this repository. Projects install it at user
  scope and never keep local copies or workarounds; a fix is a reviewed pull
  request here, then `apm update -g`.
- No paid agentic workflow. The default MCP servers (`shared`) are documentation
  lookups and a read-only GitHub server; servers that can change external state,
  such as Postman, are opt-in through their package. See
  [MCP adoption](../docs/mcp-adoption.md).
- Git is allowed here only: commit on request; push, pull request and auto-merge
  after approval of the exact command. Prefix rules and terminal approvals are
  speed bumps; the boundary is hosted.
- The agent uses a write-role machine account (classic `public_repo` token,
  no `workflow` scope; fine-grained tokens cannot act as a collaborator on a
  personal repository). Before inviting it, restore code-owner review in the
  `main` ruleset and its governance pin: since 2026-12 the ruleset requires one
  approval without code-owner review so the Dependabot workflow can approve
  tested Dependabot commits, and a write account could push to a Dependabot
  branch. The only bypass is the
  admin role in `pull_request` mode, so the owner can merge their own pull
  requests and nobody can push directly.
- Source package manifests declare no APM package dependencies (only their MCP
  servers). A consumer pins one generated profile meta-package, which pins
  `shared` and the selected source packages; see the
  [profile guide](../.agents/agentic-setup/profiles.md).
- Evidence: [improvement loop](../docs/feedback.md), the native-rule behavior
  tests, and a user-scope install in a throwaway profile.
