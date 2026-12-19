# APM policy

[apm-policy.yml](../apm-policy.yml) is an explicit, strict baseline:

- The source-repository baseline allows no package dependencies. Consumer
  policies must separately allow the selected profile and its pinned Agent Kit
  source-package dependencies.
- MCP servers are limited to the reviewed names in the policy. They are declared
  in place (`self_defined: allow`) over `http` or `stdio` only, and never from the registry.
  The inventory and the way the allow list stays in step with every package
  manifest are in [MCP adoption](mcp-adoption.md#policy-alignment).
- Lifecycle scripts are denied. Hooks are delivered only as the reviewed Git guard.
- Explicit manifest includes, integrity hashes, and drift failures are required.
- Unknown policy keys are rejected by the toolkit, including nested keys.

## Enforcement

APM 0.39.4 defaults `enforcement` to `warn`, not `block`; the explicit
`enforcement: block` is an intentional override. Policy applies to `install`,
`compile`, `run` and `pack`. `fetch_failure: block` separately
rejects policy-fetch failures and does not replace rule enforcement.
APM defaults `mcp.trust_transitive` to `false`; source and consumer templates omit
it to use that default. The toolkit treats omission as `false`, accepts explicit
`false` for compatibility, and rejects `true` and false-like values.
Unknown policy keys are also rejected. These defaults are checked against the pinned
APM parser and its [versioned policy schema](https://github.com/microsoft/apm/blob/v0.39.4/docs/src/content/docs/reference/policy-schema.md);
recheck them when upgrading APM.

```powershell
task verify -- source
task verify -- profiles
uv run --locked apm policy status --policy-source ./apm-policy.yml --check --json
```

Run APM policy commands from the repository being inspected. Consumers use
`apm audit --ci --policy ./apm-policy.yml` after installation; no Agent Kit
wrapper is required.

**APM does not automatically select every project-local policy file during
installation.** A checked-in filename is not an install-time enforcement boundary.
The profile source checks validate Agent Kit's canonical packages, but they do
not wrap or authorize a consumer's direct APM invocation. Consumers must require
policy and audit checks in CI; organization-managed policy is the install-time
enforcement boundary where available.

`version` is a policy revision, not a minimum CLI version. The exact CLI version
is pinned in the Python manifest and lock, then checked at the executable boundary.
The pinned APM 0.39.4 ([pin evidence](sources.md#pins)) writes
`lockfile_version: '4'` and reads lock versions 1 to 4; the toolkit ledger
verifier accepts the same range. In CI, `apm install` with a committed lock
behaves like `apm install --frozen`. Frozen installation fails with
the unrecorded paths instead of rewriting an incomplete lock, verifies local
snapshots against locked hashes, and fails closed when an explicitly supplied
policy cannot be loaded. Dependency allow lists match the source selected by a
manifest `replace` rule, such as a local path `../catalog/profiles/shared`, not
the original package identity. Before changing the pin, test the current lock against frozen
install and rerun the APM smoke. Change the pin only through the reviewed
dependency workflow.
Every policy key this repository uses is valid in APM policy; APM also
supports `unmanaged_files`, `executables` and `compilation` sections that this
baseline does not set.

## Scope

- `APM_NO_SCRIPTS=1` disables APM lifecycle scripts in controlled processes.
  APM describes it as a [test safety switch](https://github.com/microsoft/apm/blob/v0.39.4/docs/src/content/docs/reference/environment-variables.md),
  not a production trust policy or a general sandbox.
- `APM_NON_INTERACTIVE=1` forces non-interactive behavior; the same
  [environment variable reference](https://github.com/microsoft/apm/blob/v0.39.4/docs/src/content/docs/reference/environment-variables.md)
  lists it for automation and tests. The APM adapter, verification gates,
  and smoke commands also close stdin and enforce timeouts.
- Root first-party content is trusted by APM; review it as executable context.
- Native host authorization remains separate from this policy. Its MCP
  allowlist checks server identities, not endpoint equivalence, authentication,
  or effective tool permissions.
- The session-entry hook is advisory and grants no authorization.
- There is no bundled shell-filter security boundary. Enforce restrictions through
  native approval modes, least-privilege identities, and managed controls.
- Never use force, strip, disabled policy, or weakened hashes to make a gate pass.
- Generated profile meta-packages resolve pinned source-package dependencies.
  Their own manifest declares the selected MCP servers directly, so APM's
  default false transitive-trust policy is sufficient.
- Consumer policies should allow only the Agent Kit profile and source-package
  paths needed by the selected profile, plus its reviewed MCP names. Keep the
  consumer lockfile under review; the source-repository policy is not inherited.

## What the policy does not do

`apm-policy.yml` governs package sources, primitive trust, manifest contents,
integrity and auditing. It is not a Git-command permission file. For example:

```yaml
dependencies:
  allow: []
manifest:
  scripts: deny
```

In the source-repository policy these sections mean "accept no dependency
packages or lifecycle scripts." A consumer configures its own dependency
allowlist for Agent Kit profile packages and their source dependencies. These
sections do not mean "deny `git add`." The Git rules live in the delivered hook
policy below.

APM 0.39.4 policy `executables` rules are package-scoped, not a per-file
SHA-256 allowlist, and `executables.deny_all` would also block the hook and
self-defined MCP servers this kit delivers, so the policy omits it. Executable content is constrained by the closed schemas
that the repository's `task verify -- source` gate enforces (see below), not by
a consumer-facing Agent Kit command.

## Delivered hooks and MCP servers

Hooks and MCP are delivered by APM, not copied by hand:

- **Hook.** `shared` ships one `preToolUse` hook, [git-guard.json](../packages/shared/.apm/hooks/git-guard.json):
  `bash ./scripts/git_guard.sh` and
  `powershell -NoProfile -ExecutionPolicy Bypass -File ./scripts/git_guard.ps1`,
  with `timeoutSec: 30` and `onFailure: "block"`. The launchers
  [git_guard.sh](../packages/shared/.apm/hooks/scripts/git_guard.sh) and
  [git_guard.ps1](../packages/shared/.apm/hooks/scripts/git_guard.ps1) start
  [git_guard.py](../packages/shared/.apm/hooks/scripts/git_guard.py) beside them
  with the hook payload on stdin; it runs the
  [guard](../packages/shared/.apm/hooks/scripts/tool_guard.py) with
  [git-guard.policy](../packages/shared/.apm/hooks/scripts/git-guard.policy).
  APM merges it into `.github/hooks/` and `.claude/settings.json`. Every profile includes `shared`.
  APM deploys a hook command only when it names one package-contained script
  after a plain interpreter without shell expansion (`$(...)`, backticks,
  parentheses or the `&` call operator); it skips any other entry with a
  "not deployed" warning. A Group Policy that enforces `AllSigned` blocks the
  unsigned `git_guard.ps1` launcher.
  This maintainer repository declares no packages (`dependencies: {}`), so it
  registers `git_guard.py` directly at project scope in
  [.github/hooks/git-guard.json](../.github/hooks/git-guard.json) and
  [.claude/settings.json](../.claude/settings.json).
- **MCP.** Each profile manifest declares the selected `dependencies.mcp`;
  Copilot CLI and Claude Code share the project `.mcp.json`. Provenance
  rejects additional servers in `.github/mcp.json`, which Copilot CLI also reads.
- **Closed schemas.** `task verify -- source` rejects any hook or server outside the
  schema in [executables.py](../src/agent_kit/core/executables.py): hooks run only a
  bundled `./scripts/<name>.sh` through `bash` or `./scripts/<name>.ps1` through the
  fixed `powershell` launcher, and hook scripts are flat `.py`, `.policy`, `.sh` or
  `.ps1` files; servers are `https` or loopback `http`
  without credentials, `bunx --bun pkg@x.y.z`, or `docker run -i --rm image@sha256:...`;
  names must appear in the policy allow list.
- **Git scope.** Git is read-only for agents in every checkout, including this
  one: `diff`, `status`, `log`, `show`, `blame`, `ls-files` and `rev-parse`.
  Staging, commits, stash, branches, fetch, pull, push, pull requests and merges
  are operator commands; the agent hands back the diff and exact commands.
  `AGENT_KIT_DIR` (`task checkout:register`) only lets maintainers edit the
  guard sources. Hosted rulesets remain the server-side boundary.
  The native layers in this checkout follow the same read-only surface: VS Code
  prompts with the guard's own Git and `gh` inspection expressions from
  [native.py](../scripts/checks/native.py), Claude denies a maintained list of
  the usual mutation spellings (a Claude deny always beats an allow), and tests
  check that the guard, Claude and VS Code agree on a shared command set.
- **Tooling and comments.** Shared instructions require explicit user
  authorization before changing tooling, dependency files, agent configuration,
  CI or repository metadata, including generated changes. They also preserve
  correct comments unless a rewrite is requested or related behavior makes them
  inaccurate. The hook asks for recognized writes and generators; stronger
  denials still apply. The exact covered names, conservative matches and bypasses
  are in the [guard reference](../packages/shared/.apm/skills/kit-agent-runtime/references/guards.md).
  In Copilot cloud and CLI autopilot, `ask` is denied rather than prompting.
- **Activation.** Editing canonical source does not update the existing
  user-scope installation used by this checkout. Audit the owned output before
  an update; an operator must approve and perform the user-scope update. Verify
  the installed revision and behavior in each actual host after the update.
  Once a reviewed package containing the change is available, the operator can
  preview its update with `apm update --global --dry-run <installed-package>`;
  this may contact the package source. Review the plan and existing output
  before approving the exact update. An uncommitted source edit is not itself
  an installed or published package.
- **Safety rules.** The same hook also denies credential-file access, recursive
  deletion, disk formatting, downloaded/encoded script execution, TLS bypass,
  privilege escalation, environment dumps, database mutations and unaudited
  installers. Remote state is operator-only like Git: SSH and remote sessions,
  Azure, Azure DevOps, Terraform, azd, Kubernetes and Helm changes, sign-ins
  and credential reads, container registry pushes, package publication,
  `glab`/`tea`/`hub` writes, mutating HTTP requests to non-loopback hosts, and
  GitHub, GitLab and Azure DevOps MCP write tools are denied. See the [rule reference](../packages/shared/.apm/skills/kit-agent-runtime/references/guards.md).
  Database inspection still needs a read-only identity; regex matching is not a
  SQL parser. Installation is operator-only: this hook cannot prove an audit ran.
- **Requirements.** Python 3.13 on `PATH`. The registration names both a `bash`
  and a `powershell` command because Copilot hosts read the key for their shell;
  the cloud agent runs Linux and honors only `bash`. The bash launcher tries
  `python3` then `python`; the PowerShell launcher prefers `python.exe` and
  `python3.exe`. Both skip pyenv-win shims and `WindowsApps` Store aliases.
  Without a usable interpreter, the launcher reports a block and exits 2.
  The PowerShell launcher supports Windows PowerShell 5.1, and the `bash`
  registration works from a POSIX `sh` host with Bash on `PATH`. Both launchers
  propagate the guard's verdict. Supported Claude Code versions enforce
  `onFailure: "block"`; see the Copilot CLI timeout limitation below.
- **Copilot reads Claude hooks.** Copilot hosts also load hooks from
  `.claude/settings.json` (shown as "repo settings"), and a `command`-only entry
  is copied to both shells. On Windows, PowerShell then fails to parse bash
  syntax, so the hook errors and every tool call is denied. Every Claude guard
  therefore carries its own `powershell` command: APM adds one for consumers,
  and [native.py](../scripts/checks/native.py) requires one here. With both
  Copilot and Claude targets the guard runs twice per Copilot tool call; each
  run has its own timeout, and the duplicate is accepted over leaving either
  host unguarded. The dependency runs one way only: the Copilot registrations
  in `.github/hooks` never reference `.claude` or `CLAUDE_*`, so Copilot, and
  the cloud agent that reads only `.github/hooks`, stay guarded without the
  Claude file; a test runs the Copilot guard with no Claude variables set.
- **Paths.** The commands use `./scripts/<name>.sh` and `./scripts/<name>.ps1`,
  relative to the hook file. APM installs the scripts to
  `.github/hooks/scripts/<package>/scripts/` for Copilot and
  `.claude/hooks/<package>/scripts/` for Claude Code and rewrites each command
  to that directory, so a
  command never depends on the session's working directory. The policy file
  sits beside the launcher, which passes it to the engine, and JSON assets are
  avoided in the script directory because Copilot's hook loader rejects JSON
  files without a `hooks` key.
- **Failure semantics.** Copilot treats a command `preToolUse` hook that crashes
  or exits non-zero as a denial. A timeout fails open in the Copilot CLI but is
  reported as an errored hook, and so a denial, in VS Code. Interpreter start-up
  under on-access antivirus scanning takes 3–13 s, so the registration sets
  `timeoutSec` to the schema maximum of 30 rather than a tighter budget that
  would deny every tool call on a loaded workstation. A hook runs on every
  tool call, so this repository's own registration starts the guard on the
  `.venv` interpreter and falls back to `uv run` only without one: `uv run`
  adds 6–11 s per call on a OneDrive checkout. Claude Code blocks only on exit code 2; any other
  failing status is a non-blocking error unless the hook sets `onFailure`. The
  hook sets `"onFailure": "block"` (Claude Code 2.1.295 and later), so a
  missing interpreter or a traceback also blocks; the closed schema in
  `executables.py` accepts only `block` for that field. The launcher and engine
  still return 2 for every unreadable payload, invalid policy, or engine that
  cannot be imported. The source hook omits `type`, because `command` is the
  default; APM adds it for Claude. `git-guard.policy` sets only its rules and
  relies on the engine defaults for `fail_mode`, `mode` and `max_input_bytes`
  (see the [guard reference](../packages/shared/.apm/skills/kit-agent-runtime/references/guards.md)).
- **Approval.** To require review before executables land, add an
  `executables: {allow: {}}` block to the consumer `apm.yml`, then run
  `apm approve <package>` (`--user` for user scope). Approve parked transitive
  MCP servers the same way with `apm approve`, or with `--trust-transitive-mcp`.
- **Pins.** Dependabot cannot bump `apm.yml` pins. Review MCP versions manually.

A hook is not a sandbox: it sees only the literal tool input, and a capable agent
can evade it through indirection (variables, generated scripts, interpreters,
encoded payloads, symbolic links) or through a tool the policy does not name.
It never approves a call; an unmatched call keeps the host's normal permission
flow. Keep native approvals, least-privilege identities and branch protection.
Hooks for Git itself (pre-commit, commit-msg, pre-push) are a different layer
that runs on the developer's machine and can be skipped with `--no-verify`; see
the `kit-git-hooks` skill, and keep CI as the enforcement boundary.

Inspect the decision for a Git mutation (prints `deny` and exits 1):

```powershell
$hooks = 'packages/shared/.apm/hooks/scripts'
python $hooks/tool_guard.py explain --policy $hooks/git-guard.policy --tool Bash --command 'git commit -m x' --cwd .
```

`AGENT_KIT_DIR` must name an existing absolute directory. Symlinks are resolved before
containment checks; missing/relative scopes never relax a rule. When
installing virtual packages directly, include `shared` alongside each optional
package. For a profile, reference its generated APM manifest; it declares the
selected source-package closure.

Sources: [APM governance](https://microsoft.github.io/apm/consumer/governance-on-the-consumer-ramp/),
[APM hooks and commands](https://microsoft.github.io/apm/producer/author-primitives/hooks-and-commands/),
[Copilot hooks](https://docs.github.com/en/copilot/reference/hooks-reference)
and [Claude hooks](https://code.claude.com/docs/en/hooks). `task apm:smoke`
checks delivery with the pinned APM CLI in disposable folders; native host
activation remains a separate check.
