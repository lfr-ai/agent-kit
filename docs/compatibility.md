# Compatibility

## Contract

| Surface | Current evidence |
| --- | --- |
| APM CLI 0.39.4 | Pinned distribution; real install/compile smoke gates |
| Copilot and Claude source-package delivery | `task apm:smoke` (CI `smoke` job): four composed selections through installation, compilation, audit and frozen provenance/resource checks; loaded Windows hosts can exceed the default deadline ([details](#smoke-process-boundaries)) |
| Repository-owned Copilot and Claude roles | Native source projections and synthetic metadata/selection tests |
| Consumer native agent roles | `task apm:smoke` native proof: released-APM installation, exact roster comparison, audits and frozen replay for all three target selections |
| Native IDE/model/cloud sessions | Not certified by file or APM smoke tests |
| Other agent runtimes | Not selected or claimed supported |
| User-global installation | Not performed automatically |
| Agent Kit command-line interface | None; consumer installs use Microsoft's `apm` command |

The source primitive format is portable; interpretation is not universally portable.
Tools, models, permissions, hook events, MCP transports, and discovery need
separate certification for each exact host/version.

The catalog-driven profile generator writes only contained, ledger-owned files.
It refuses links, unowned outputs and independent edits before refreshing
generated packages. Consumer installation is performed by pinned APM.

The optional maintainer source-archive builder uses the atomic output
adapter: it supports Windows and modern Linux with `renameat2`; other platforms
fail explicitly rather than falling back to overwrite-prone publication.
Windows publication tolerates short-lived access/sharing denials with four
bounded delays totaling 1.5 seconds. Every attempt retains atomic no-replace
rename, rejects an existing destination and rechecks symlink/junction paths.
Persistent denials and unrelated permission errors remain explicit failures.

Planned output components must be safe Windows regular-file names on every
platform. Trailing dots/spaces, reserved device names, alternate-stream colons,
and disallowed/control characters fail before staging writes. This intentionally
rejects names that a Unix filesystem might otherwise permit: composition must
not silently rename files or produce an archive that cannot be relocated.

Maintainer APM checks use the launcher recorded by the pinned distribution in
the active Python environment's scripts directory, not an unrelated executable
on `PATH`. Installations without that recorded executable fail explicitly.
Command timeout values must be finite and positive; NaN and infinity are invalid
configuration.

### Smoke process boundaries

`task apm:smoke` gives each APM command a 120-second deadline, including
policy status, lock generation, compilation, audit and frozen replay. Override it
explicitly with `-- --timeout-seconds N` (positive integer). Commands announce their
deadline and elapsed time; vendor stdout/stderr stream directly instead of
remaining hidden in captured pipes. Standard input is closed.
Timeouts and interrupts terminate the command's process tree, not just the
Windows launcher. Windows process-tree cleanup and launcher reaping each have
a separate 30-second bound; process creation itself is subject to OS delays.

Source-smoke workspaces live beneath `build/`, with isolated home, cache and
trust state. A Git discovery ceiling prevents them from inheriting this
checkout's remote: otherwise APM's automatic organization-policy discovery can
probe `gh auth token` and remote policy repositories even for a dependency-free
fixture. Explicit local policy status and audit checks remain mandatory;
no policy, integrity, trust or provenance check is disabled.

Both the composed-source and native fixtures run `apm lock --target` with
the selected targets before the first install. This creates a fixture-specific
lock without deploying files. APM 0.39.4's lock command does not accept
`--policy`; both the initial install and frozen replay still explicitly select
`./apm-policy.yml` with `security.integrity.require_hashes: true`.
The initial install passes `--no-frozen`: the generated lock omits MCP server
state, and APM installs as `--frozen` whenever `CI` is set and a lock exists.
The later replay remains explicitly `--frozen`.
The native fixture's local replacements cover the current shared profile.
If that profile gains a dependency, update the replacements alongside it;
otherwise lock generation may attempt to resolve the new dependency remotely.

`task apm:smoke` first tests native profile dependency resolution, then the
composed source selections. `task apm:smoke -- --native` runs only the bounded
native proof. It copies unchanged generated packages into a
disposable catalog, relocates the fixture, and uses APM 0.39.4 root `replace`
rules for the pinned profile and its transitive dependencies; policy allow
lists match the replacement source ([policy](policy.md#enforcement)). APM alone installs
the native files; the consumer starts without role files. The check compares
actual filenames, full provider metadata and bodies to the shared renderer,
rejects unselected-target output, audits both installs and requires frozen replay
to preserve the lock. This tests local resolution of the generated `shared`
profile, not fetching an unpublished release tag or every profile's entire closure.
All portable profiles' native dependency references are covered structurally.
Native fixtures use short system-temporary paths because APM replacement
staging can exceed Windows path limits beneath a deep checkout. Their home,
cache, trust state and Git discovery remain isolated in the temporary fixture.
The native proof compares exact inventories of 18 Copilot, 18 Claude and 36
combined roles.

On a loaded Windows host, frozen native installation and combined source
installations can approach or exceed the 120-second default deadline, and a
heavily loaded host can exceed even an explicit `-- --timeout-seconds 300`.
A pass under an override is evidence for that deadline only, not for the
default deadline or native IDE/model execution. The default stays at 120
seconds. Installation, compilation and audit output before a timeout do not
replace a missing frozen-replay result. `WinError 5 Access is denied` in APM's
staged-activation rename identifies the failure mode documented in
[microsoft/apm#3386](https://github.com/microsoft/apm/issues/3386). The smoke
retries Windows timeouts and access-denied failures; neither counts as a pass.

The pinned APM writes `lockfile_version: '4'` and reads versions 1 to 4; the
toolkit ledger verifier accepts the same range. Deployment rows keep `kind`,
`target`, `value`, `runtime`, `scope`, `owners`, `active_owner` and
`content_hash`.

The pinned APM creates a local installation identity, separate from source and
deployment ownership. With a valid ledger, provenance accepts only its paired
`.apm-local/.gitignore` (`*` plus newline) and `.apm-local/installation`
(32 lowercase hexadecimal characters plus newline). Invalid pairs, extra
files and links remain errors. The marker never grants ownership or replaces
the deployment audit.

Installation may warn when the organization's private policy repository is
unavailable. The smoke runs explicit local policy status and post-install
audit checks. Those checks do not select the local policy for installation
or establish that organization-policy discovery succeeded.

The pinned APM can also record hashes on MCP URI rows during replay. These fingerprint
individual native configuration entries, not filesystem paths. Source provenance
requires project ownership, a declared server, a selected runtime and the exact
canonical JSON hash of its authored projection. Native configuration is checked
separately against that projection. Undeclared or retargeted registrations,
rewritten hashes over changed configuration, and non-JSON declarations remain
errors; no additional runtime or source ownership is inferred.

See Python's [subprocess timeout contract](https://docs.python.org/3/library/subprocess.html)
and APM's [governance discovery contract](https://microsoft.github.io/apm/enterprise/governance-guide/).
Slow environment startup can still exhaust a deadline; that is a reported
failure, never a passing runtime certification.

### Legacy deployment-ledger recovery

A legacy local deployment row is an APM deployment-ledger entry that still
records a resource whose source was renamed or deleted while its local owner
remains valid. Reinstalling both targets keeps the row, so the explicit audit
fails `deployed-files-present`; that is a ledger limitation, not source drift.
The supported [prune workflow](https://microsoft.github.io/apm/reference/cli/prune/)
repairs orphan packages and invalid owners, not a missing file whose local
owner remains valid.

Recover with only the pinned APM CLI:

1. Preserve the failed audit, lockfile and current generated bytes.
2. In a disposable copy, replace only the affected skill's source with its
   authenticated version from the last Git revision that contains the
   recorded resource.
3. Run `apm install --root <destination> --target copilot,claude --no-trust-bin --audit block`
   from that source copy. APM materializes the real resource and records
   concrete target ownership.
4. Run the same command from an unchanged current-source copy. APM retires the
   obsolete, target-owned resource and its receipt through normal reconciliation.
5. Audit from the destination using `apm audit --ci --policy apm-policy.yml`.
   Compare every original generated file and all authored source bytes.
6. Confirm that deliberately changed output still fails in the disposable copy
   before applying the proven sequence to the checkout.

Expected result: the audit passes, only the obsolete receipt and its
compatibility indexes change, current generated bytes and authored sources are
preserved, and the retired resource is absent from both targets and the
lockfile. The procedure uses no ledger mutation API, hand edit, force, strip or
policy bypass. It is not a general repair command. Stop if authentic source or
equivalent evidence for the recorded resource is unavailable; never fabricate
an obsolete resource merely to satisfy an audit.

A local skill update can return success while reporting an untrustworthy
deployment baseline and then remove the skipped skill's generated files during
cleanup. An ordinary installation into the empty destinations restores the
current skill without force or manual edits. Always inspect the installed
inventory and audit after refresh: an installation exit code alone is
insufficient. This does not authorize blind retries or ledger repair.

## Native exceptions

- Roles use one procedure body with separately rendered native metadata, flat in
  `.github/agents` and `.claude/agents`.
- There is no shell-less tier: verifiers (analysis, review and checks) get only
  read/search plus a shell for offline inspection, without edit or delegation;
  implementers receive explicit bounded capabilities and
  coordinators use available worker IDs only.
- Copilot visibility/delegation flags (`user-invocable`, `disable-model-invocation`,
  `agents`) have no claimed Claude equivalent and are unsupported on the github.com
  cloud agent.
- Claude `Agent(...)` limits apply when selected as the main agent, not as a worker.
- Model availability depends on the actual provider and account. Configured small
  worker choices are a preference, not proof every host supports them.
- `CLAUDE.md` imports `@AGENTS.md`. Claude Code 2.1.277 and later reads
  `AGENTS.md` itself only when no `CLAUDE.md` exists, so removing the import
  would drop the shared policy. Copilot CLI reads both files and expands the
  import, so it loads `AGENTS.md` twice. VS Code skips `CLAUDE.md` because the
  workspace sets `chat.useClaudeMdFile` to false.
- The Copilot harness, Copilot CLI and VS Code also run the `.claude/settings.json`
  hooks. `chat.useClaudeHooks` (default false) affects only VS Code's Local
  harness. The Claude registrations of the session, edit-feedback and answer
  hooks ignore payloads that carry `timestamp`, which only Copilot and VS Code
  send, so each hook does its work once per event.
- Agent Host follows its harness; Local workspace settings do not override it.
- The session hook only checks the existence of context entry files and reports
  missing files. It never denies ordinary editing or claims to filter shell commands.
- The edit feedback hook runs after edit tools and returns findings as context.
  It is advisory: hosts that skip `PostToolUse` lose early feedback, not a gate.
  Copilot honors the hook `matcher` from CLI 1.0.63; without it, every tool call
  pays a blocking interpreter start. VS Code validates the field, but no runtime
  filter is verified there, so the script also ignores non-edit tool names.
- The answer guard is a completion check, separate from the blocking
  pre-tool guard. Copilot Autopilot
  renders only the `task_complete` summary, so a `preToolUse` hook denies that
  call until the summary contains the `tldr;` handoff and no pointer to text
  elsewhere ("summary below", "report above", "see above"); it checks shape, not
  content. Claude's `Stop` hook blocks such a final message and yields
  once `stop_hook_active` is set. Unreadable input, completion arguments without
  a text `summary`, or a missing `last_assistant_message` allow the turn, because
  Copilot caps no repeated denials. In VS Code the hook also starts before every
  other tool call and ignores it. Plain-text final answers in Copilot and VS Code
  chat stay unguarded because the `agentStop`/`Stop` payloads there are not
  verified to carry the message. Like the git guard, the Copilot registration
  starts the stdlib-only script on the project interpreter in isolated mode
  (`python -I`), with an offline `uv run --no-project` fallback, so a blocking
  call never waits on a lock check or environment sync.

Repository projection ownership requires canonical, runtime-specific role paths
and attested hashes. Existing unowned files are never adopted, even with identical
bytes. The drift check inventories root and nested roles under this repository's
`.github/agents` and `.claude/agents` and reports nested files as unexpected.
Flat output is the renderer's ownership contract, not a claim that all hosts
ignore nested files. The check reports unknown roles without deleting them or
scanning user-global discovery.
Session hooks use `--no-sync`; provision their locked environment with the audited
`task bootstrap` workflow before session entry.

Source and CLI tests do not prove native approvals, sandboxing, or cloud behavior.
Before production rollout, exercise actual hosts with synthetic repositories,
record versions and results, and test both allowed and denied operations.

## GitHub Copilot CLI

Copilot CLI 1.0.89 evidence is offline inspection in this checkout (`copilot instruction
list`, agent and skill discovery); no model session or approval prompt is
exercised. It uses the same generated files as the IDE adapters:

| Surface | Discovered from | Note |
| --- | --- | --- |
| Repository instructions | `.github/copilot-instructions.md`, `AGENTS.md`, `CLAUDE.md` | Merged without precedence; the CLAUDE.md import loads AGENTS.md twice. |
| Path instructions | `.github/instructions/`, `.claude/rules/` | Both targets load; each rule appears twice. |
| Roles | `.github/agents/`, `.claude/agents/` | `.github/agents` wins by name. |
| Skills | `.agents/skills/`, `.claude/skills/` | First match by name wins; no duplicates. Later CLI releases also read `.github/skills/`, which this repository does not generate. |
| Hooks | `.github/hooks/`, `.claude/settings.json` | Combined, so the session, edit-feedback and answer-guard hooks start from both files; the Claude registrations exit without work on Copilot payloads (they carry `timestamp`). Not exercised live. The `copilot` session and edit-feedback hooks emit both the flat `additionalContext` field and the nested `hookSpecificOutput` shape; the answer guard emits both deny shapes. |
| MCP servers | `.mcp.json` | Loaded only in a trusted folder and subject to organization policy; `.vscode/mcp.json` is ignored. |

Prompt files are IDE-only. Claude permission rules in `.claude/settings.json`
are not Copilot CLI tool approvals; use `--deny-tool` or user settings for that
host. The duplicated instructions are the accepted cost of
supporting Claude Code and both native targets; they add context,
not conflicting rules, because both copies come from the same source.

## Package boundaries

The profile generator emits one compact APM meta-package manifest per portable
catalog profile and two shared native packages under `profiles/native/`.
Each profile pins its selected source-package closure and both native packages.
Native dependency objects use `git`, `path`, `ref` and `targets` so APM 0.39.4
selects only the provider-specific package for each target; a package's top-level
`targets` declaration alone is not the dependency selection contract.
The packages explicitly include `.apm/agents/`, containing the shared renderer's
18 canonical roles: `kit-orchestrator`, `kit-debug` and all 16 workers.
No custom consumer installer or copied native discovery tree is needed.
The same ledger, containment, collision checks and atomic rollback own profile
manifests and native package files. That ledger is not the consumer's APM lock.

Composed manifests exclude `.apm/skills`, `.agents/skills` and `.claude/skills`
from compilation's application-placement scan. APM installation still
delivers the selected skills and resources. This prevents the optimizer from
treating on-demand templates as application files and generating nested always-on
context inside skill assets. Source, installed bytes and both native rosters are
checked before and after frozen installation. The default command deadline
applies; explicit slow-host overrides are described in
[smoke process boundaries](#smoke-process-boundaries).

The catalog composer is an internal maintainer service for validating and
generating profile packages and this repository's native projections. There is no
consumer-facing Agent Kit compose or session-selection command. Consumers select
the smallest profile in `apm.yml`; this does not hide pre-existing
parent/user/plugin capabilities or disable host tools.

`task release:build` (or `scripts/build_capabilities.py` directly) creates a
maintainer source archive; it is not the consumer installation path, a native plugin, or a
dependency-resolved APM bundle. Consumers install the generated profile
directory through APM, which then resolves the pinned source-package closure.

## Integrations and application checks

The root workspace manifests select three reviewed remote services. The shared
editor resource retains inactive examples for the full integration inventory;
portable APM defaults remain deny-by-default. Authentication and host approval
remain user-controlled. None are started by profile generation, resource checks or APM
smoke. Configuration location and host discovery remain version-dependent. No
Windows process sandbox is claimed, and command-hook permissions are not tool
approval rules. See the [MCP adoption record](mcp-adoption.md).
Application DI/port/migration/license checks are not replaced by passing toolkit
checks. See [exclusions and disposition](capability-review.md#exclusions-and-disposition).
