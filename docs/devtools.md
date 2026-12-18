# Developer tooling

Task runs recurring workflows, `task verify -- <gate>` runs one check, and the
owning CLI handles one-off work. Prerequisites: [contributing](../CONTRIBUTING.md).

## Entry points

Use these targets from a terminal, CI or an agent. The
[VS Code task adapter](editor.md#taskfile-targets-and-vs-code-tasks) offers
shortcuts for a subset of them; it does not define the workflows.

| Need | Command |
| --- | --- |
| List targets | `task` |
| Audit locks, install Python/Bun environments and hooks | `task bootstrap` |
| Full read-only gate, including coverage | `task verify` |
| One gate (source, drift, roles, docs, ...) | `task verify -- source` |
| Locked dependency vulnerabilities (network) | `task verify -- dependencies` |
| Exact versions, frozen hooks, image digests | `task verify -- pins` |
| Python conventions, named numbers, docstrings | `task verify -- conventions` |
| Explanations for active suppression comments | `task verify -- suppressions` |
| Tests, or a pytest selector | `task test`, `task test -- tests/integration` |
| Fast subset | `task test -- -m "not integration and not guards and not slow"` |
| tox Python matrix and coverage | `uv run --locked --no-sync tox`, `... tox -e unit` |
| Read-only format, lint, types | `task verify -- format`, `task verify -- lint`, `task verify -- types` |
| Fast inner loop (fix, types, unit and property tests; no guards or integration) | `task check` |
| All pre-commit-stage hooks | `uv run --locked --no-sync pre-commit run --all-files` |
| Conventional Commit | `task pr` prompts without `--message`; the `commit-msg` hook runs `cz check` |
| Version and changelog preview / preparation | `task version:preview`, `task version:prepare` |
| Release products / operator publication | `task release:build`, `task release:publish TAG=v0.1.0` |
| Pull request delivery preflight (read-only) | `task pr -- status` |
| Operator delivery in one resumable command from any stage: commit, push, open, checks, repair, squash merge, switch to the base branch | `task pr -- --message "fix(x): ..."` |
| Real APM delivery | `task apm:smoke` |
| Re-register the clone path on Windows | `task checkout:register` |

One-off commands, not Task targets:

```powershell
uv run --locked --no-sync python scripts/verify.py --help
uv run --locked python -m scripts.checks.resources --json
uv run --locked python -m scripts.render_native --write
bun run --bun jscpd
uv run --locked --no-sync python scripts/build_capabilities.py --profile fullstack
uv run --locked --no-sync python packages/delivery/scripts/bootstrap_azure.py --help
```

Notes:

- The [Taskfile](../Taskfile.yml) owns targets; [editor tasks](editor.md#start)
  launch a curated subset. A public target should combine steps or enforce
  meaningful defaults, prerequisites or safety checks. Use internal targets
  for shared implementation steps and the owning CLI for standalone commands.
- Share editor-task defaults only where VS Code's schema permits inheritance,
  such as `problemMatcher`. Process tasks retain their own `type`, `command`
  and arguments. Keep Taskfile command order, prompts and dependency-audit
  boundaries explicit rather than extracting aliases solely to save lines.
- MCP pins in `apm.yml` are checked by `task verify -- source`; Dependabot
  cannot bump them.
- The verifier never syncs dependencies; a stale lock or missing tool fails.
  See the [verification contract](verification.md).
- Test tiers: [tests/README.md](../tests/README.md); tox matrix
  concurrency: [PROJECT.md](../PROJECT.md#commands).
- Keep the clone on a local, non-synced path such as `C:\dev`, not a OneDrive
  known folder like Documents: sync and real-time scanning then process every
  generated `.venv`, `.tox`, cache and copied Terraform provider file. A
  [Dev Drive](https://learn.microsoft.com/windows/dev-drive/) with Defender
  performance mode is faster still; it needs Windows 11 22621.2338+, 50 GB free
  disk and local administrator rights. To move, clone fresh (or delete `.venv`
  and `.tox`, whose launchers hold absolute paths), then run `task bootstrap`;
  on Windows it also re-registers the checkout. `task verify` warns, without
  failing, while the clone is inside a OneDrive folder, and the session-start
  hook tells agents to report it. The git guard hook starts Python on every
  agent tool call, so a synced folder turns each call into seconds of latency
  and can trip the hook timeout ("hook errored" denials).
- Microsoft Defender also scans every file open and process start in real time,
  and the test suite starts hundreds of Terraform, Bicep, Git, Bash and Python
  processes. Several agent sessions or editors running suites at once multiply
  that cost. On managed devices, Defender for Endpoint policy owns exclusions and
  [performance mode](https://learn.microsoft.com/defender-endpoint/microsoft-defender-endpoint-antivirus-performance-mode);
  request them from IT rather than turning protection off.
- Infrastructure tests use the host `bicep` and fail, rather than skip, below the
  pinned floor; run `az bicep upgrade` when they report an older CLI. Keep
  several GB free: each worker renders full projects under `%TEMP%`, and
  `uv cache prune` reclaims unused cache entries.
- Workload queue, worker sizing (`AGENT_KIT_TEST_WORKERS` overrides it) and
  session deadlines: [tests/README.md](../tests/README.md#running). Iterate with
  `task check`, then the touched gates; the full `task verify` runs in CI.
- During local workload scopes, unset `GOMAXPROCS` and `RAYON_NUM_THREADS`
  default to at most two for child tools that honor those settings. Values that
  are already set are kept, and CI receives no such defaults. These are
  per-process Go and default Rayon pool limits, not machine-wide CPU caps; see
  the [Go runtime](https://pkg.go.dev/runtime#hdr-Environment_Variables) and
  [Rayon thread pool](https://docs.rs/rayon/latest/rayon/struct.ThreadPoolBuilder.html#method.num_threads)
  documentation.
- `AGENT_KIT_DIR` handling: see [improve the kit](feedback.md#change-a-capability).
- [conventions.py](../scripts/checks/conventions.py) owns the AST gate
  (`--templates --only magic-number` for templates). Name nontrivial numbers;
  `0`, `1`, `-1`, annotations and test expectations are exempt. Docstrings use
  double-backtick literals; Markdown uses single backticks.

## Hooks and runtimes

[.pre-commit-config.yaml](../.pre-commit-config.yaml) owns hook order, frozen
SHAs, and [hook stages](https://pre-commit.com/#confining-hooks-to-run-at-certain-stages).
There is no pre-push or manual hook stage.

The advisory [edit hook](../scripts/edit_feedback.py) resolves and deduplicates
edited paths, batches Ruff checks and separates convention checks by options
for source, tests and templates. Long path lists split into bounded command
lines. All subprocesses share 20 seconds. A timeout asks for `task check`;
it does not mark unchecked files clean. In the mixed-file regression fixture
(five source files, two tests, one template and a repeated source path) this
reduces launches from 25 to five. This measures launches, not elapsed time.

| Stage | Quality checks |
| --- | --- |
| Per edit | Focused `task test -- <file-or-node>` and advisory agent edit checks |
| Local inner loop | `task check`: Ruff fixes and formatting, types, import contracts, fast unit and property tests |
| Pre-commit | Staged-file hygiene, schemas, secrets, spelling and lint; workflow changes trigger Actions scans; the native contract also runs on deletions |
| Pre-commit, dependency or license policy changes | Lock and audit hooks match dependency inputs; the license check also matches the allowlist. Expect these commits to take longer. |
| Commit-msg | Commitizen validates the message; no test suite runs at commit time |
| Full verification | Types, architecture, provenance, pins, docs and other static gates, followed by every test tier with branch coverage; use `task verify -- <gate>` for targeted agent handoff |
| CI only | All-file hook sweep, dependency audit before installs, duplication, OS/Python matrix, APM consumer smoke, hosted scans, and artifact validation |

CI's [all-file hook sweep](../.github/workflows/toolkit-ci.yml) skips the
local branch hook and checks owned by other jobs: `uv-lock`,
`dependency-audit`, `dependency-licenses`, and `native-contract`. The audit
and verify jobs must still succeed for the required summary to pass.

The local `executables-have-shebangs` hook reads Git index modes instead of
working-tree permissions, which differ on Windows and Linux. It checks text
files marked executable in Git, preserves literal filenames, and decodes Git's
NUL-delimited paths as UTF-8. The reverse shebang-to-executable check remains
the upstream hook.

The local `native-contract` hook runs [native.py](../scripts/checks/native.py)
on every commit (it reads a fixed set of files, so it is fast and also catches
deletions and dependency changes). It detects an Autopilot default, an automatic
question reply or a drifted hook launcher before push; `--no-verify` and `SKIP`
bypass it, so the `native` gate in `task verify` and CI stays authoritative.

Bootstrap installs only the `pre-commit` and `commit-msg` hook types, so a
`.git/hooks/pre-push` file in a clone is stale and safe to delete. Local hooks reuse the bootstrapped environment
(`uv run --locked --no-sync`); only `dependency-licenses` syncs, and only after
`dependency-audit` has audited the lock. Changes to either uv workspace
manifest (the toolkit or runtime package) or to `uv.lock` select the local
lock, audit, and license hooks; see
[dependency security](dependency-security.md).

| Requirement | Detail |
| --- | --- |
| Node.js | Needed for upstream Node hooks managed by pre-commit |
| Bun | Runs locked jscpd with `bun run --bun jscpd`; bootstrap uses `bun install --frozen-lockfile`; [bunfig.toml](../bunfig.toml) disables lifecycle scripts; CI's pin is in [toolkit-ci.yml](../.github/workflows/toolkit-ci.yml) |
| Network | Dependency audit and package resolution |

On Windows, `task bootstrap` refuses a `uv` that resolves to a `.bat`/`.cmd`
version-manager shim (for example pyenv-win's, left by `pip install uv`): each
call through it can take seconds to minutes under load, alters child
environments (hooks then ignore `SKIP`), and pushes agent hooks past their
timeouts. Run `Get-Command uv -All`, then use the native `uv.exe` by putting its
directory first on `PATH`, or remove the stray copy from that interpreter
(`python -m pip uninstall uv`, then `pyenv rehash`); do not rewrite user-global
shims by hand.

Generated capabilities, native agents and locks get read-only checks; only
the four whitespace/newline/line-ending/BOM fixers exclude owned outputs. Fix
canonical source and regenerate with its owner; never edit attested output.

## Defaults and intentional overrides

- Large-file and branch checks keep their defaults (500 kB, `main`/`master`).
- yamllint, Import Linter and CSpell use native discovery. Hook `args` replace
  upstream arguments: a CSpell override of only `--cache` would drop
  `--gitignore --files`.
- jscpd reads [.jscpd.json](../.jscpd.json); review it on updates.
- [ruff.toml](../ruff.toml) owns formatter, complexity and lint limits; Ruff and
  ty infer the Python target from `requires-python`. Use postponed annotations, stream writes instead of `print`, and
  stdlib-only PEP 723 asset scripts (`dependencies = []`). `T201` and `INP001`
  have no source exemption.
- Other tool settings live in the [owning configurations](../PROJECT.md#commands).
- `--locked`, read-only format checks, LF normalization, explicit secret
  baselines, stage restrictions, pins and least-privilege permissions are
  policy; do not remove them to shorten a command.

The offline docs gate checks local files, not external links or anchors, and no
tool checks external links automatically: third-party hosts time out at random
and make CI unreliable. Check an external link by hand when you add one.

### Lint policy versus audit discovery

Policy is the project's chosen rules, limits, exceptions and failure behavior.
Selecting `C90` enables Ruff's complexity check; `max-complexity` configures its
limit. They do not compete. Leaving a setting out uses the tool's default; it
does not disable the selected rule.

Keep only intentional overrides, and check the installed tool's effective
settings before removing one. Current Ruff limits are:

| Configuration | Complexity | Arguments | Branches | Returns | Statements |
| --- | --- | --- | --- | --- | --- |
| [Root](../ruff.toml) | 6 | 8 | 8 | 6 | 40 |
| Generated API starter | 10 | 5 | 12 | 6 | 50 |
| [Audit template](../packages/workflows/.apm/skills/kit-codebase-audit/assets/ruff-audit.toml.template) | 10 | 6 | 12 | 6 | 50 |

The root intentionally overrides Ruff's defaults; the starter keeps the native
limits, while the audit template permits six arguments. These are different
consumers, not configuration drift. Specialist security or modernization
profiles select only the rules relevant to their purpose.

`ruff check .` returns failure for violations. `ruff check --exit-zero .`
reports the same violations without failing because of them; invalid
configuration and tool failures still fail. Use the latter for an explicit
audit, not CI enforcement. Separate files are useful when an audit selects
additional rules, but are not required merely to change failure behavior.

The duplication template similarly retains its intentional source scope and
threshold. jscpd 5.4.1 respects `.gitignore` by default, so the template sets
no `gitignore` option. See the
[portable configuration guide](../packages/workflows/.apm/skills/kit-duplication-review/references/jscpd-configuration.md)
for consumer-specific exclusions and the supported opt-out.

### Convention ownership

Comment prose has one owner, the
[shared readability instructions](../packages/shared/.apm/instructions/kit-readability.instructions.md),
for code, configuration and templates; both Python instruction sets defer to it.
This avoids conflicting Python-specific prose rules. Prose consistency remains
heuristic review guidance, not static or runtime certification; see the
[bundled checker contract](../packages/backend/.apm/skills/kit-python-service/SKILL.md#bundled-checkers)
for the AST gate's limits. In this repository, INI comments belong on separate
lines: inline text is retained in values, as recorded by the
[INI regression](../tests/guards/test_devtool_workflow.py).

The [Python instructions](../.apm/instructions/kit-python.instructions.md) and
[portable checker](../packages/backend/.apm/skills/kit-python-service/assets/check_python.py)
own the Python contract. Prefer a complete one-line summary for simple helpers.
Expand documentation when constraints, side effects, return semantics or errors
need explanation, not because a function is public or has several parameters.
Do not repeat signatures mechanically or add empty sections; supplied sections
must remain accurate. Nontrivial private helpers need useful explanations too.

Private `_UPPER` constants are unannotated; public constants use explicit
`Final[T]`. This is a local convention: bare `Final` is valid Python typing and
supports inference. `Final` prevents rebinding during static checking, not
mutation of a referenced dictionary. Keep constants with their semantic owner;
extract shared definitions only for genuinely shared knowledge.
Enums reject accidental aliases and retain explicit serialized values.
Boundary type, path and URL checks remain necessary even when a native parser
handles syntax.

When changing a rule, prove the default gate discovers the affected package or
template and rejects a forbidden synthetic fixture. An import configuration
must cover optional adapters and public composition facades too. Metadata
presence alone proves neither enforcement nor native agent behavior.

PEP 8 recommends keeping acronym chunks uppercase in class names, such as
`APMCLIAdapter`. A pinned version stays a string unless ordering or version
arithmetic requires a parser. Positional indexes such as `items[0]` are not
automatically unexplained magic numbers; name protocol versions, units and
opaque capture groups when that clarifies their meaning.

The `# /// script` block in portable scripts follows
[PyPA's inline metadata specification](https://packaging.python.org/en/latest/specifications/inline-script-metadata/).
Keep this machine-readable metadata; place long procedural guidance in linked
references rather than expanding every module's docstring.

### Exceptions must explain intent

Every active suppression needs a short, specific reason. Name the narrow rule
and explain why it does not apply; a rule code or “reviewed exception” is not a
reason. Remove obsolete suppressions rather than justifying them after the fact.
The [suppression gate](../scripts/checks/suppressions.py) runs in `task verify`
and CI. It checks authored code and templates,
not dependencies or generated projections. It checks for an explanatory reason,
not its capitalization or punctuation; reviewers still decide whether the
exception is justified.
Keep reasons in the directive only when the tool supports trailing prose.
For directives whose tail is parsed as rule names or ignored words (for example
CSpell, yamllint and hadolint), use a separate preceding comment.
Test skips and expected failures need their native `reason`; they must not hide
a failed required acceptance check. Ruff checks unused `noqa` directives too.

Configuration exclusions follow the same rule. Strict JSON cannot carry
comments, so the rationale for these settings is recorded here.
CSpell, jscpd, markdownlint-cli2, Ruff and ty honor `.gitignore`, so
their exclusions list only tracked paths.

| Configuration | Exception and reason |
| --- | --- |
| [cspell.json](../cspell.json) | `useGitignore` skips ignored dependencies, caches and reports. CSpell's default dictionaries (including companies, softwareTerms, public-licenses and filetypes) stay active; the file adds bash, django, powershell, python and the project word list. Word lists, generated projections and locks are not authored prose. Regexes skip literal newline/tab escapes before a word, Unicode and URL percent escapes, color codes and regex character classes such as `[Ss]ecret`. Only in `git-guard.policy`, skip the `pattern` values because they are executable regex syntax; descriptions and reasons stay checked. |
| [.jscpd.json](../.jscpd.json) | Same structure as master-worktree: `threshold` first, then the ignore set for environments, build output, reports, docs and generated agent adapters. `format` limits the scan to authored Python, TypeScript/JavaScript, HCL and Bicep; `minLines` filters trivial syntax. The `jscpd` CI step (toolkit-ci `precommit` job) fails when duplicated lines exceed `threshold` percent; it is repository-wide, so it is not a commit hook (locally: `bun run --bun jscpd -c .jscpd.json .`). Fix by extracting shared code, and lower the threshold as duplication falls. |
| [ty.toml](../ty.toml) | Only include roots are configured; ty's default exclusions and `.gitignore` skip caches, environments and build output. `src`, tests, scripts, guards and portable package Python remain checked. |
| [.coveragerc](../.coveragerc) | coverage.py's default exclusions already skip `if TYPE_CHECKING:` blocks, `...` placeholders and `pragma: no cover`; the file adds only the `__main__` launch guard. Executable implementations and CLI behavior remain test obligations. `[paths]` maps the runtime installed in a temporary directory back to its source. Data goes to `build/coverage/.coverage` and the XML report to `build/coverage/coverage.xml`, which CI uploads. |
| [.coderabbit.yaml](../.coderabbit.yaml) | Review canonical source rather than generated projections; CodeRabbit already skips `*.lock` files, so only other lock files (`apm.lock.yaml` and the `.agents/agentic-setup` ledgers) are listed. Ruff replaces overlapping Flake8/Pylint feedback. Hosted configuration is not proof the service is active. |

[Source selection](../src/agent_kit/infrastructure/catalog.py) prunes
bytecode, Git internals, Node dependencies and caches; such files in composed
output still fail provenance. The [APM adapter](../src/agent_kit/infrastructure/apm.py)
times out at 900 seconds by default; the [smoke](../scripts/apm_smoke.py)
deadline is described in [compatibility](compatibility.md#smoke-process-boundaries).
Both use the pinned environment's APM launcher. Nonzero exits and timeouts fail.

## Scanner configuration discovery

A committed configuration does not prove a hosted scanner reads it.

| Tool | Native CLI / pre-commit | CodeRabbit |
| --- | --- | --- |
| Ruff | Closest `ruff.toml`, `.ruff.toml` or `pyproject.toml` | Same hierarchy |
| ty | [ty.toml](../ty.toml): source, scripts, tests, guard, `packages` | None; CI checks types |
| actionlint | Hook arguments here; supports standard config discovery | Default configuration only |
| zizmor | `.github/zizmor.yml`, `.github/zizmor.yaml`, `zizmor.yml`, `zizmor.yaml` | Same list |
| Gitleaks / Betterleaks | `--config`, `GITLEAKS_CONFIG`, `GITLEAKS_CONFIG_TOML`, then `.gitleaks.toml` | `gitleaks` key runs Betterleaks with bundled defaults |
| OSV-Scanner | `osv-scanner.toml` beside each scanned file; `--config` overrides | Uses repository `osv-scanner.toml` |
| detect-secrets | `--baseline .secrets.baseline` passed explicitly | None |

- zizmor policies only enforce the
  [Dependabot cooldown](dependency-security.md#why-there-is-no-global-resolver-cooldown).
  actionlint's `-ignore`
  covers the unsupported `$/` workflow-call diagnostic and the exact source-bound
  Python check action reference. Native schemas, delivery closure checks and
  governance validate those references; unknown actions are not ignored.
  Remove each syntax exception when actionlint supports it.
- Do not add empty Gitleaks/OSV suppression files without a reviewed exception.
- Hosted checks are advisory and may skip or use other versions.
- Run `ty check` at the root; `ty check packages` finding no files is not evidence.

Sources: [CodeRabbit tools](https://docs.coderabbit.ai/tools/index),
[LanguageTool](https://docs.coderabbit.ai/tools/languagetool),
[Betterleaks](https://docs.coderabbit.ai/tools/betterleaks),
[hosted zizmor](https://docs.coderabbit.ai/tools/zizmor),
[hosted actionlint](https://docs.coderabbit.ai/tools/actionlint),
[zizmor discovery](https://docs.zizmor.sh/configuration/),
[actionlint configuration](https://github.com/rhysd/actionlint/blob/v1.7.12/docs/config.md),
[OSV configuration](https://google.github.io/osv-scanner/configuration/),
[Gitleaks configuration](https://github.com/gitleaks/gitleaks#configuration),
[detect-secrets](https://github.com/Yelp/detect-secrets).

## Python exception contracts

`TRY003` and `TRY004` have no exemptions: exception classes own messages; do not
bypass them with `noqa` or message variables. Wrong types raise `TypeError`,
invalid values `ValueError`. [InputTypeError](../src/agent_kit/core/errors.py)
marks expected input failures: validation reports a finding and the CLI exits 1.
Portable scripts own local exceptions and import nothing from the toolkit.
See [TRY003](https://docs.astral.sh/ruff/rules/raise-vanilla-args/),
[TRY004](https://docs.astral.sh/ruff/rules/type-check-without-type-error/) and
[TypeError](https://docs.python.org/3/builtins/exceptions.html#TypeError).

## JSON and VS Code

The [editor contract](editor.md#workspace-contract) owns recognized filenames.
Keep strict **.vscode/settings.json** with `check-json` and no exclusions;
renaming to **settings.jsonc** breaks discovery.

## Copier template

The root [copier.yml](../copier.yml) renders the
[starter](../packages/starter/README.md) from **packages/starter/template**. Keep
it that way: render only selected workflows and toolchains; keep Task small and
Bun/Node/Python pinned; keep recognized editor filenames; declare no executable
`_tasks`, so rendering never requires `--trust`; test fresh renders and updates
in disposable projects.

## Primary references

- [Ruff print rule](https://docs.astral.sh/ruff/rules/print/)
- [uv scripts](https://docs.astral.sh/uv/guides/scripts/)
- [pre-commit](https://pre-commit.com/), [hooks v6.0.0](https://github.com/pre-commit/pre-commit-hooks/tree/v6.0.0), [identify](https://github.com/pre-commit/identify)
- [CSpell hook manifest v10.4.0](https://github.com/streetsidesoftware/cspell-cli/blob/v10.4.0/.pre-commit-hooks.yaml)
- [Bun run](https://bun.sh/docs/runtime), [Bun lockfile](https://bun.sh/docs/pm/lockfile), [setup-bun](https://github.com/oven-sh/setup-bun/tree/v2.2.0)
- [jscpd](https://github.com/kucherenko/jscpd/tree/v5.4.1),
  [yamllint](https://yamllint.readthedocs.io/en/stable/configuration.html)
- [VS Code settings](https://code.visualstudio.com/docs/configure/settings), [JSON and JSONC](https://code.visualstudio.com/docs/languages/json)
- [Task style guide](https://taskfile.dev/docs/styleguide)
- [pytest
  durations](https://docs.pytest.org/en/stable/how-to/usage.html#profiling-test-execution-duration),
  [xdist
  distribution](https://pytest-xdist.readthedocs.io/en/stable/distribution.html),
  [pytest-timeout session
  timeout](https://github.com/pytest-dev/pytest-timeout#session-timeout)
- [Copier updates](https://copier.readthedocs.io/en/stable/updating/), [trusted tasks](https://copier.readthedocs.io/en/stable/configuring/#tasks)
