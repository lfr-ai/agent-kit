# Agent Kit project facts

## Identity

- Package: `agent_kit`, Python maintainer tooling; consumers install APM profiles
  and do not need an Agent Kit Python package or executable.
- Toolkit version: 0.1.0, pre-release adoption baseline.
- Package manager: uv; commit `uv.lock`. Task owns local and CI gates.
- Python: 3.13 baseline. Maintainer APM CLI: `apm-cli==0.39.4` in the dev group.
- Agent Kit has no command-line entry point of its own. The internal
  [APM adapter](src/agent_kit/infrastructure/apm.py) invokes Microsoft's
  external `apm` executable for maintainer policy and audit checks; it is not
  an Agent Kit command-line entry point.
- Profile source: [catalog.json](catalog.json); generated APM meta-package
  manifests: described in [the profile guide](.agents/agentic-setup/profiles.md);
  policy: [apm-policy.yml](apm-policy.yml).
- Repository initialization, remote ownership, branch rules, and publication are
  operator actions.
- Ownership/contact source: [.github/maintainers.json](.github/maintainers.json);
  owner `@lfr-ai`, public repository `lfr-ai/agent-kit` on `main`.

## Commands

```powershell
task bootstrap
task check
task verify
task profiles:build
task apm:smoke
```

Development loop, cheapest first:

| When | Runs | Command |
| --- | --- | --- |
| Each agent edit | Ruff and convention checks on the edited file (bounded, advisory) | Claude/Copilot edit hook |
| While iterating | One test file or node | `task test -- <path>` |
| Before committing | Format and lint fixes, ty, import contracts, `unit` and `property` tests not marked `slow` | `task check` |
| Operator `git commit` | File-scoped hygiene, secrets, Ruff, commit message | pre-commit hooks |
| Operator `git push` | Nothing locally; CI runs every gate | none |
| Operator before review, and in CI | Lock check, every static gate, every test tier including `guards`, `integration` and `slow`, coverage | `task verify` |

- `task check`: the fast inner loop; it may rewrite formatting and skips
  integration tests, the repository-contract `guards` tier and `slow` tests.
  Append the guard file that covers a touched path
  (`task check -- tests/guards/test_context_budget.py`). Like Git hooks, it runs `uv run --locked --no-sync` and never
  installs, so run `task bootstrap` after pulling a `uv.lock` change.
- `task verify`: runs `uv lock --check` first, then the read-only static gates
  in parallel with a pass/fail and timing summary, then tests only after every
  static gate passes; `task verify -- static` runs only the static gates. Worker and gate limits are in
  [tests/README.md](tests/README.md#running). The static gates cover formatting, lint, types,
  import architecture, source and profile contracts, native roles and drift,
  capability coverage, conventions, suppression reasons, governance, delivery
  workflows, dependency licenses, pins and docs; the test gate runs every tier
  with branch coverage. It does not update outputs or synchronize dependencies.
  With a current lock it needs no network (`uv lock --check --offline` passes);
  after a `pyproject.toml` change, uv may need the package index to resolve.
  It does not run markdownlint, CSpell or yamllint: those are Git hooks,
  run in CI through `pre-commit run --all-files`. Provision the reviewed
  environment with `task bootstrap` first.
- `task verify -- dependencies`: network audit of the locked dependencies before
  installation. `task verify -- pins` rejects floating versions, mutable hook
  revisions, undigested images and package runners. See
  [dependency security](docs/dependency-security.md).
- `task verify -- source` runs the [source checker](scripts/checks/source.py)
  to validate the canonical catalog and package sources. This is maintainer
  tooling; consumers install a profile through APM.
- `task profiles:build`: regenerate compact APM profile manifests from
  `catalog.json` and the canonical `packages/*/apm.yml` manifests. Consumers do
  not run this task.
- `task bootstrap` needs uv and Bun: it audits `uv.lock` and `bun.lock`, installs
  both locked environments, then installs Git hooks.
  Task children default `AGENT_KIT_DIR` to the actual checkout root unless the
  caller already set it. On Windows,
  bootstrap also registers it in the user environment for future processes;
  `task checkout:register` repeats that step after moving the clone.
  Fully restart VS Code and terminals to inherit the persisted value.
- Azure identity setup is a one-off command, not a Task target:
  `uv run --locked --no-sync python packages/delivery/scripts/bootstrap_azure.py <explicit arguments>`.
  It is separate and offline by default. It neither installs tools nor discovers the current Azure account.
  Only an operator's `--apply` permits bounded cloud changes after verifying the
  supplied tenant/subscription. See [Azure bootstrap](packages/delivery/docs/bootstrap.md).
  It grants Reader, not workload deployment or state-backend permissions.
- `task test` runs every tier; pass pytest selectors after `--`.
  `task verify -- tests` adds branch coverage. Test tiers are described in
  [tests/README.md](tests/README.md).
- Verification, test-running pytest controllers and APM smoke share a workload
  queue and size workers by CPUs and memory (`AGENT_KIT_TEST_WORKERS`
  overrides); see [tests/README.md](tests/README.md#running).
- For one small test file, `task test -- <path> -n 0` avoids parallel-worker
  startup; `--lf` reruns previous failures. Use the default parallel run for
  broader coverage. Do not run full verification, the interpreter matrix and
  all-file hooks after every edit or concurrently in one checkout.
- Generated applications have a separate cloud-free local workflow; see
  [the starter](packages/starter/README.md#fast-local-path).
- `uv run --locked --no-sync tox` runs the locked tox Python 3.13/3.14 and coverage
  environments sequentially; use `-- -e unit` for one environment. Do not run
  it concurrently with `task verify`, which writes the same coverage reports.
- Tool configuration lives in its own file: [ruff.toml](ruff.toml), [ty.toml](ty.toml),
  [pytest.ini](pytest.ini), [.coveragerc](.coveragerc), [tox.ini](tox.ini),
  [.cz.toml](.cz.toml) (commitizen), [.yamllint.yaml](.yamllint.yaml),
  [.markdownlint-cli2.yaml](.markdownlint-cli2.yaml), [cspell.json](cspell.json),
  [.jscpd.json](.jscpd.json),
  [package.json](package.json) with [bun.lock](bun.lock) and
  [bunfig.toml](bunfig.toml) (locked JavaScript tooling), and
  [.secrets.baseline](.secrets.baseline) (detect-secrets).
- `uv run --locked --no-sync pre-commit run --all-files`: pre-commit-stage hooks
  on all files (requires a git repository and Node.js for upstream Node hooks).
  Duplication runs in CI; locally: `bun run --bun jscpd -c .jscpd.json .`.
- Conventional Commits: `task pr` asks for a message when `--message` is absent,
  and the `commit-msg` hook runs `cz check` on a plain `git commit`;
  `task version:preview` previews the next version and changelog without
  changing files.
- Versioning, release builds and operator publication (`task version:preview`,
  `task version:prepare`, `task release:build`, `task release:publish`): see
  [releasing](docs/releasing.md#prepare-a-reviewed-version).
- Dependency updates: Dependabot ([.github/dependabot.yml](.github/dependabot.yml))
  for uv, Bun, GitHub Actions, pre-commit hooks, the dev container image, and
  dev container features.
- `task apm:smoke`: released APM CLI install/compile, audit and frozen-replay
  checks for generated native profile packages, then composed source packages,
  in disposable projects. `-- --native` selects only the native consumer proof.
  Local source replacements do not certify resolution of an unpublished
  profile from a remote release; see
  [compatibility](docs/compatibility.md).
- Repository-owned [capability evaluation cases](tests/evals/README.md) define
  synthetic tasks and a result format; cases are not observed passes. The
  checker validates record completeness only: it neither runs a model nor
  authenticates observations. Behavior claims require actual runs in a named
  host and version; structural and packaging checks are not live certification.
- `task apm:smoke -- --session`: actual one-skill delivery with no native roles.
- A consumer pins one generated profile meta-package in its root `apm.yml`; APM
  resolves its pinned source-package closure and owns installation, compilation,
  lockfiles, and installed-file audits.
  See the [consumer walkthrough](docs/setup-completeness.md).
- `task check` is the only target that rewrites formatting; `task verify -- lint`,
  `-- format` and `-- types` run single read-only gates.
- `task verify -- governance`: community, ownership consistency, and workflow safety.
- `uv run --locked python -m scripts.checks.governance --publication`: enforce
  personal ownership/private-contact consistency.
- `uv run --locked python -m scripts.checks.release`: inspect built products,
  version/license alignment, and checksums.
- `task verify -- coverage`: original inventory, source replacements, template syntax.
- `uv run --locked python -m scripts.checks.resources --json`: linked per-skill reference/asset/script census;
  structural resource depth, not semantic or live-runtime certification.
- `uv run --locked python .agents/guard/verify_agent_config.py`: relocation-safe
  facade for configuration-only gates; `task verify` includes these checks.
- [VS Code setup](docs/editor.md): workspace-local editor, interpreter, task,
  debugging and customization contracts; no user-global settings are installed.
- Hosted review templates are [.codecov.yml](.codecov.yml) and
  [.coderabbit.yaml](.coderabbit.yaml); they do not install or activate either
  hosted service. See [GitHub setup](docs/github-setup.md).
- `task verify -- conventions`: shared AST checker for toolkit Python rules and
  named numeric values and double-backtick docstrings across the toolkit,
  portable assets, and production Python templates; it also runs in the
  static gates of `task verify` and CI. See [hook stages](.pre-commit-config.yaml) and
  [comment review and gate limits](docs/devtools.md#convention-ownership).
- `task verify -- suppressions`: checks active suppression comments in authored
  source and templates for explanatory reasons; the same checker runs in
  the static gates. Reviewers assess the justification, and native tools
  still own directive validity and stale-suppression diagnostics.
- Task exposes recurring workflows plus a `default` target that lists them,
  not aliases for every maintainer script.
  `task verify -- <gate>` selects a named gate; one-off maintainer tools use
  their own Python entry point.
  See [developer tooling](docs/devtools.md) for defaults, hooks and template guidance.

## Boundaries

- Portable source belongs to APM bundles, not runtime discovery directories.
- Native reviewers and the advisory session-entry hook are repository-specific.
- Consumer projects own their facts, knowledge, memory, secrets, and app checks.
- [OWNERSHIP.md](OWNERSHIP.md) maps this repository's packages and responsibilities.
- [Hexagonal Architecture](.agents/knowledge-base/architecture.md) describes dependency direction.
- [Coverage](.agents/agentic-setup/coverage.json) tracks all original capabilities,
  including deliberate consolidation and consumer-owned exclusions.
