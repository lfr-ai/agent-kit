# Agent guards

Guards are small local programs that a runtime calls at a hook point. This skill
documents three: a pre-tool guard, a license guard, and a review-package gate. They are
**defense in depth**. They are not an authorization boundary, not a sandbox, and
not a substitute for native approval modes, permission rules, or managed policy.

The pre-tool guard is delivered by the `shared` package as an APM hook, so every
profile carries it. The license guard and review package stay opt-in assets that a
consumer copies, reviews and registers in a configuration file they own.

## Delivered Git guard

`shared` ships `git-guard.json`, a `preToolUse` hook whose `scripts/git_guard.py`
launcher runs `tool_guard.py` with `git-guard.policy` from `hooks/scripts/`. It never approves a
call, documents its bypasses, and is not a sandbox: a project still relies on
native controls, and the guard catches common mistakes earlier with a clearer reason.
The opt-in policy template keeps the same read-only Git rule; its additional
publication prompts apply to non-Git tools and must not replace the delivered hook.

## Threat model

| Threat | Example | Guard helps? | Primary control |
| --- | --- | --- | --- |
| Accidental destructive command | recursive delete of a root, force push | Yes, for literal spellings | Native approval prompt, branch protection |
| Secret file read | agent opens a dotenv or private key file | Yes, for named paths | Permission deny rules, secret store, file mentions off |
| Prompt-injected instruction from fetched content | page text tells the agent to pipe a script to a shell | Partly: blocks common literal patterns | Native approval, network allow lists, sandbox |
| Verification bypass | skipping commit hooks, disabling TLS checks | Yes, for known flags | CI enforces checks server side |
| Unrequested tooling changes | agent rewrites a lock, CI setting, or agent instruction during a refactor | Asks for named direct writes and literal generators | Explicit task authorization, native approvals, sandbox |
| Hook tampering | agent edits its installed hook | Denies named direct and literal shell writes | Code review, protected branches, workspace trust |
| Deliberate evasion by a capable agent | variables, aliases, generated scripts, encoded payloads | No | Sandbox, least-privilege tools, review |
| Malicious MCP server or extension | tool with a new name and arbitrary behavior | Only if the policy names it | Do not install untrusted servers; native tool approval |
| Hallucinated or malicious package | agent installs an unreviewed name (slopsquatting) | Denies literal installers, syncing and downloading runners | Audited locks, native permissions and dependency review in CI |
| Database damage | `DROP TABLE`, migration, Redis flush | Denies named SQL mutations, migration commands and write tools | Read-only identities, isolated test databases, backups and recovery drills |
| License drift in dependencies | new transitive dependency under a denied license | Yes, at check time | Dependency review in CI, legal review |

The pre-tool guard sees only the tool name and the literal tool input that the
runtime passes to the hook. It cannot see what a script will do once it runs,
what a variable expands to, or what a symbolic link points at.

## What each guard does

- `tool_guard.py` (the delivered hook engine) reads one pre-tool hook payload on stdin,
  evaluates it against a policy such as
  [the policy template](../assets/tool_guard_policy.json.template),
  and prints a `deny` or `ask` decision in the runtime's JSON shape. An unmatched
  call prints nothing, so the runtime's normal permission flow decides.
- [license_guard.py](../assets/license_guard.py) checks installed Python distribution
  metadata against [an allowlist](../assets/license_allowlist.json.template). See the
  [license guard reference](license-guard.md).
- [review_package.py](../assets/review_package.py) assembles a review package and
  fails when evidence is missing or failing. See
  [subagent-driven development](subagent-driven-development.md).

## Git scope

`git-guard.policy` and the opt-in policy template use the common engine and apply only when their hooks are
installed, enabled, and invoked by the active host.

- **Read-only Git in every checkout:** only `diff`, `status`, `log`, `show`,
  `blame`, `ls-files` and `rev-parse` are available. Staging, commits, stash,
  branch creation, `switch`, `restore`, `fetch`, `pull`, `push`, `merge`,
  `rebase`, `reset`, `tag`, worktrees and every other Git subcommand belong to
  the operator, including in the agent-kit checkout.
- **Also denied:** unsafe options (`-c`, `-C`, output redirection, external diff
  and text conversion, transport programs such as `--upload-pack`), Git and
  pre-commit environment overrides (`GIT_*=` before any command, `SKIP=` before
  Git, and persistent forms: `$env:`/`${env:}` assignments including `+=`,
  `export`, `declare`, `typeset`, `readonly`, `local`, `set`, `Set-Item`,
  `Set-Content` or `Add-Content` on `env:`, and `setx`), shell composition
  around Git, Git metadata writes (including through file tools), GitHub CLI
  use outside `view`/`list`/`diff`/`checks`/`status`/`watch` (on `pr`, `issue`,
  `run`, `release`, `repo`, `workflow`, `label`, `cache`, `ruleset`), `search`,
  `auth status` without `--show-token`, and `api` without a non-GET method,
  fields, `--input`, headers or `graphql`; GitHub MCP write tools, installing Git hooks, recognized writes
  to installed hook and settings files, and persistent `AGENT_KIT_DIR`
  registration through `setx`, `SetEnvironmentVariable`, `export`,
  `launchctl setenv`, `*-ItemProperty` cmdlets and their aliases, or the
  registry, including `reg import`, `restore`, `load`, `copy` and `regedit /s`.
- **Guard sources:** outside the checkout named by `AGENT_KIT_DIR` (compared with
  the hook payload's `cwd`), the guard's own files cannot be edited or named in
  shell commands. Inside it, maintainers can edit them; no Git rule is relaxed.
  An unset or empty `AGENT_KIT_DIR` never matches. The variable comes from the
  operator's environment and the `cwd` from the host, not from the agent. Both
  must identify existing absolute directories; symlinks are resolved before
  containment checks. Registration is documented in the repository's
  `scripts/register_checkout.ps1`.

Subcommand matches require a complete token, so an alias such as `diff-custom` is
not accepted as `diff`. Output-like long flags and attached `-o`/`-c` forms are
conservatively denied, including some harmless options.

Rules carry optional `only_in` / `except_in` fields naming an upper-case
environment variable that holds a directory; they are mutually exclusive.

```text
python tool_guard.py check-policy git-guard.policy
python tool_guard.py explain --policy git-guard.policy --tool Bash --command "git push" --cwd .
```

The second command must report `deny` and exit 1. A registered `hook` handler
instead emits the runtime's denial JSON and exits 0; exit 0 does not mean allow.
Test both the standalone script and a real host session before relying on it.
OS-level write restrictions on Git metadata, inaccessible credentials and hosted
rulesets are required for a stronger boundary.

## Tooling and metadata changes

The shared instruction requires the user to explicitly authorize an area before
an agent changes its development tooling, metadata, or generated equivalents. A
general request to implement, clean up, or modernize code is not enough. Correct
existing comments stay unchanged unless the user asks for a rewrite or a related
behavior change makes a comment inaccurate. These are instructions, not a way to
prove that a model understood authorization or comment meaning.

The delivered guard separately returns `ask` for recognized writes to:

- Agent, editor, CI, hook, and dev-container directories, including `.apm`,
  `.apm-local`, `.agents`, `.claude`, `.copilot`, `.github`, `.azuredevops`,
  `.vscode`, and `.cspell`. A `.github` directory wrapped in literal Jinja
  control tags is also recognized.
- YAML files under relative `azure-devops` directories, including conditional
  `.jinja` templates. Directory creation and operations that may move, copy, or
  remove the directory or its descendants are also recognized. Absolute paths
  inside the supplied cwd or a detected Git checkout are checked in relative
  form.
- Named dependency manifests and locks; test, lint, formatting, build, and task
  configuration; conventional `azure-pipelines*.yml` and
  `azure-pipelines*.yaml` files (including conditional `.jinja` templates);
  common repository metadata and instruction files.
- Any path under a directory named `scripts` or `tools`. This deliberately
  includes some application scripts, because their role is not inferable from a
  literal path.

The exact names are the `*-writes` patterns in `git-guard.policy`. The guard
recognizes named edit/create/patch tools, including the filesystem MCP write,
edit, move, copy, and directory-creation tools, plus common literal shell file
writers and redirection.
Common `env` and `command` prefixes, leading shell assignments, clustered
`curl`/`wget` output options, literal curl `--write-out` filenames, and wget's
default downloads are inspected. Recognized HTTP, HTTPS, and FTP remote-name
downloads are matched by the URL's local filename. For recursive or
directory-preserving wget downloads, the remote path is also checked
conservatively. Relative destinations are checked against the working directory
supplied in the hook payload, when present.
The guard does not follow a preceding `cd` or other directory-changing shell
syntax. Azure pipelines with other names outside the recognized directories are
not identified by name. File-only edits to non-YAML files under `azure-devops` are
not recognized by this pattern. Writer matching excludes input redirections,
checks output redirections separately, and combines literal PowerShell
`New-Item` path and name arguments while preserving quoted or escaped commas.
Bash commas are also treated as literal. Directory-operation matching recognizes
simple file creation without `-Force`; `-Force` can create parent directories.
Ambiguous operations can still prompt for files. Absolute paths outside the
supplied cwd or a detected Git checkout do not match the relative pattern. Jinja
matching is literal and does not evaluate conditions.
Downloader short options retain case, but their argument lists are partial;
formats and URL lists loaded from files, response-derived
names, URL decoding, recursively discovered links, other wrappers, and `env -S`
remain outside this literal check. `wget --spider`
does not download the requested file, but it can still write logs, cookies, or
an HSTS database. Recognized output paths are checked; the default user-scope
HSTS database needs native controls.
It also asks for `uv add/remove --no-sync`, `uv init`, `uv lock` other than
`--check`, `pre-commit autoupdate`, package-manager `init`, `npm pkg set/delete/fix`,
package version changes, APM install/update/compile/lock, Cargo and Go dependency
changes, and Terraform provider-lock generation. Read-only APM dry runs do not
ask under the generator rule. Unsynced dependency changes are still subject to
the repository's dependency-audit workflow. Existing deny rules always win;
installed guard registrations, Git hook installation, and user-scope APM
installation or trust changes remain operator-only.
The installed-hook denial also covers the hook directories and their immediate
agent-configuration parents, even when a requested directory creation would be
harmless; an operator handles those cases.

To limit matching time, dependency invocations with 20 consecutive option
groups can be denied even when they are read-only or include `--no-sync`.
Simplify such commands rather than disabling the guard.

An explicit user request and a native approval are separate: the hook cannot see
or validate the conversation. Approve only the intended call, preferably once.
The host may deny `ask` rather than prompt, including Copilot cloud and CLI
autopilot. A timeout, disabled hook, unknown tool or command, script, interpreter,
alias, symlink, or unlisted file can bypass matching. A shell copy that merely
reads a protected path can also prompt because literal writer matching does not
reconstruct full command semantics. Configure native permissions and an OS
sandbox for stronger controls; do not treat this list as exhaustive containment.

For Claude Code, an operator can add path-specific `Edit` ask rules, such as
`Edit(/pyproject.toml)` and `Edit(/.github/**)`, to the appropriate settings
source; the paths are relative to that source. These examples are not a complete
policy and cannot control arbitrary subprocesses. For a VS Code Copilot session,
choose Manual permissions, avoid broad saved approvals, and review the exact
path. Its sandbox covers terminal children, not every agent tool; configure
read-only paths separately where supported, then inspect `/sandbox policy`.
Windows sandboxing is experimental. Copilot CLI applies filesystem checks to its
built-in file operations in software and OS controls to sandboxed processes.

Changing the kit's canonical source does not update an existing user-scope or
project installation. Audit the installed output first, then have the operator
review and update the selected APM revision and verify the host registration.

## Safety rules delivered with Git restrictions

These are deny rules, not optional approval prompts:

| Category | Examples denied | Safe neighbor |
| --- | --- | --- |
| Secret files | `.env`, private keys, cloud credentials, Docker credential config | Sanitized `.env.example` |
| Dependency installation | `pip install`, `python -m pip install`, `pipx upgrade`, `uv sync`, `uv run` without `--no-sync`, `uv run --with`/`-w`, `bun install`, `npm update`, downloading runners; global options before the subcommand do not change this | `uv audit --locked`, `uv run --locked --no-sync pytest`; `uv add --no-sync` asks |
| Recursive deletion and disks | `rm -rf`, `Remove-Item -Recurse`, formatting devices | Deleting one approved leaf file |
| Remote or hidden execution | Download piped to shell, encoded PowerShell | Downloading source for review |
| Database writes | SQL write/DDL literals, Alembic migrations, Redis/Mongo writes, named database execution tools | SELECT with a read-only identity |
| Remote access | `ssh`, `scp`, `sftp`, remote `rsync`, SSH key changes (`ssh-keygen -t`/`-y`/`-R`, `ssh-add <key>`/`-D`), `Enter-PSSession`, remote `Invoke-Command`, `ngrok`, `devtunnel`, `code tunnel` | Local commands and file tools; `ssh-add -l`/`-L` and `ssh-keygen -l` fingerprints |
| Cloud, Azure DevOps and clusters | `az` changes, sign-ins and deployment verbs, including suffixed verbs (`upload-batch`, `create-for-rbac`) and `deallocate`/`up`/`acr build`/`tag`/`command invoke`; `az rest` with `--body` or a method other than GET, or a Key Vault data-plane URL; `az devops invoke` with `--in-file` or a non-GET `--http-method`; credential reads (`get-access-token`, `get-credentials`, `generate-sas`, `secret show`/`download`, `list-keys`, `list-publishing-profiles`); `az repos`/`pipelines`/`boards` writes; `New-Az*`/`Set-Az*`/`Remove-Az*`/`Connect-AzAccount`, `Get-AzAccessToken` and Az key, secret or credential reads; `terraform apply`/`destroy`/`import`, `azd up`/`deploy`/`down`, `kubectl apply`/`exec`/`delete`, `helm install`/`upgrade` | `az … list`/`show`/`query` (including `az storage queue list`, `az boards query` and `az repos pr list`), `az rest` and `az devops invoke` GET (both default to GET), `az storage blob download`, `az bicep build`, `az deployment … what-if`/`validate`, `terraform plan`, `kubectl get`/`logs`, `helm list` |
| Containers | `docker`/`podman` `push`, `login`, `prune`, `secret create`, `--push`, `--privileged`, host namespaces or a root bind mount; `oras`/`crane`/`skopeo` push and copy | `docker build`, `docker run app pytest -k login`, `docker compose up` |
| Package publication | `npm`/`pnpm`/`yarn`/`bun` `publish` or `login`, `uv publish`, `twine upload`, `cargo publish`, `dotnet nuget push`, Maven/Gradle `deploy`/`publish` | `npm run check`, `npm test -- --grep login`, `uv build` |
| Other forges | `glab`, `tea` and `hub` beyond literal `view`/`list`/`diff`/`status`, like `gh` | `glab mr view 1`, `tea pr list` |
| Mutating HTTP | `curl` `-X POST`/`PUT`/`PATCH`/`DELETE`, `-d` (also bundled, as in `-sd`)/`--data`/`--json`/`--form`/`-T`, `wget --post-data`, `Invoke-RestMethod -Method Post` or `-Method:Post`/`-Body`, `http POST` | GET requests; any method when every URL is `localhost`, `127.0.0.1` or `[::1]` |
| Forge MCP writes | Named GitHub, GitLab and Azure DevOps MCP write tools (`issue_write`, `create_pull_request`, `run_workflow`, `wit_update_work_item`, …), plus any tool from a server named `github`, `gitlab`, `ado` or `azure-devops` whose name contains a change verb (`create`, `update`, `delete`, `merge`, `trigger`, `retry`, `reply`, `link`, …) | `get_*`, `list_*`, `search_*` and `*_read` tools |
| Verification bypass | TLS/certificate verification disabled | Normal verified HTTPS |
| Secrets and privilege | Dumping all environment variables, `sudo`, `chmod 777` | Inspecting an approved non-secret variable |

This hook does not remember a successful dependency audit. Installation stays
operator-only: audit the changed locks, then perform a locked sync outside the
agent. MCP server startup is host-controlled, not a shell tool call; exact server
pins and host consent remain separate requirements.

Database patterns are deliberately conservative, not a SQL parser. They may also
match SQL inside a test fixture or documentation command. Generic query tools,
stored procedures and unknown tool names may evade them; read-only database
roles, environment isolation and backups are the actual boundary.

Remote, cloud, container, publication and forge rules match a command at the
start of a shell segment, after environment assignments, `sudo`, `uv run`, a
directory prefix (`/usr/bin/ssh`, `.\gradlew.bat`) or a `pwsh`, `bash` or
`cmd` wrapper with its options, so searching text that names these commands
stays allowed. An `az` verb counts only as the last word before the first
option, and `kubectl`, `helm`, `terraform`, `azd`, `docker`, `npm` and registry
verbs only as the first word after global options, so argument values and
commands run inside a container stay allowed. A host-privilege flag such as
`--privileged` counts anywhere in a container command. Commands are matched
case-insensitively, so `curl -F` (form upload) cannot be told from `-f` and is
not matched, while `curl -D` (dump headers) is denied like `-d`. Scripts,
aliases, `Start-Process`, unusual global options, quoted paths with spaces,
schemeless remote hosts beside a loopback URL and unlisted CLIs can
evade these rules; least-privilege tokens, read-only MCP modes (the shared
GitHub server sends `X-MCP-Readonly`), Azure RBAC and branch rulesets remain
the boundary. Claude deny rules and VS Code terminal approvals natively cover
the usual spellings of these shell rules; the hook is authoritative. Mutating
HTTP stays hook-only because native rules cannot express its loopback
exemption, and MCP tool rules are hook-only.

Reads are allowed only when the command proves they are reads. `az rest` and
`az devops invoke` default to GET, so a body, input file or another method
makes them writes. A remote shell such as `ssh host cat file` stays denied
because the guard cannot prove the remote command is read-only, and it uses
the operator's keys. `git` anywhere in a command, as in
`az devops invoke --area git`, trips the Git rule; use `az repos` instead.
`;`, `&`, `|`, `<` or `>` after a `gh` command is denied even inside a quoted
`--jq` filter, so filter in a separate step. `ssh-keygen -l` cannot read keys
under `.ssh/`, a secret path; inspect a copied public key elsewhere.
Bundled short flags (`gh api -iX DELETE`), abbreviated options
(`az rest --meth put`) and glued values (`-mput`, `-b@body.json`) count as
writes.
Claude denies only the usual write spellings, so a Claude-allowed spelling
still meets the hook.

## Policy model

Each rule has an `id`, a `decision` (`deny` or `ask`), a `match` target, a
`pattern` (Python `re.search`, case-insensitive), a `reason`, and an optional
`tools` pattern that must fully match the tool name. Precedence is deny, then ask,
then no output. The guard never emits `allow`, because an `allow` from a hook can
skip the runtime's own approval prompt.

| Target | What is matched |
| --- | --- |
| `tool` | The casefolded tool name |
| `command` | Each whole command view, so pipelines such as download-then-shell match |
| `segment` | Each command piece split on `;`, `&`, `&&`, `\|\|`, `\|`, newlines, parentheses, `$(`, and backticks |
| `literal-segment` | Recognized shell commands split into quoted arguments and operators, excluding shell comments; option recognition stops at `--` |
| `path` | Each named path field, each patch file header, and each token of each command segment |
| `write-path` | Paths from named file-write tools, or quoted literal paths in recognized shell writer segments and redirection targets; editor views, reads and unknown tools do not match this target |
| `directory-write-path` | Paths named by directory-creation, move, copy, and other recognized shell operations that can mutate directories, excluding redirection operands; ambiguous file moves can also match |

Normalization before matching:

- Unicode compatibility normalization and removal of invisible format characters;
  literal policy tokens are casefolded after case-sensitive escapes and downloader
  short options are interpreted.
- Line continuations for POSIX shells, PowerShell, and `cmd` are joined.
- Commands are checked as written and, for recognized shells, with comments
  removed and genuine continuations joined. Quote- and escape-stripped
  spellings are checked too.
- Paths use forward slashes, collapse repeated separators, resolve `.` and `..`
  lexically, decode UTF-8 escapes in `file://` URIs, drop NTFS stream suffixes
  such as `:$DATA`, and drop trailing dots and spaces that Windows ignores. File
  URI authorities and drive roots are retained; invalid UTF-8 follows `fail_mode`.
- Write paths inside the cwd also get a cwd-relative spelling. With an absolute
  cwd, the guard checks for a `.git` marker in up to 32 locations, including the
  cwd. If found, write paths inside that checkout also get a Git-root-relative
  spelling. This is lexical matching, not symlink resolution. A missing
  marker or relative cwd leaves Git-root-relative matching absent; filesystem
  errors follow `fail_mode`.
- Literal matching handles ordinary quoted arguments, PowerShell escapes,
  here-strings and block comments. CMD treats `#` and single quotes as literal
  text. The guard is not a full shell parser; interpolation and other dynamic
  syntax can still evade it. For `uv run`, put `--no-sync` before the command and
  before options with separate values; other arrangements can be denied
  conservatively.
- Generic terminal tools use PowerShell-style escaping on Windows and POSIX
  escaping elsewhere; explicitly named Bash, PowerShell and `cmd` tools use
  their respective escapes. A terminal configured for another shell can differ.
- Recognized shell tools have an additional limit of 65,536 characters across
  their commands after Unicode normalization and casefolding, including expanded
  literal escapes. Internal syntax markers do not count toward this limit;
  marker-encoded tokens have a separate 131,072-character processing bound.
  Normalized shell write-path candidates have the same separate, conservative
  limit. Named paths and cwd together, and generated cwd-relative
  and Git-root-relative write-path variants, each have a separate limit of 65,536
  characters. The variant budget conservatively counts joined path lengths before
  lexical normalization, so short resulting paths can also exceed it. Larger calls
  follow `fail_mode`; split them into smaller calls. These bounds reduce timeout
  risk but cannot guarantee that a host will finish evaluating the hook.

Top-level policy fields:

| Field | Default | Meaning |
| --- | --- | --- |
| `schema_version` | required, `1` | Closed schema; unknown fields are errors |
| `fail_mode` | `closed` | What happens when a call cannot be evaluated |
| `mode` | `enforce` | `audit` reports would-be decisions on stderr and emits nothing |
| `max_input_bytes` | 2 MiB | Larger payloads are evaluation errors, never truncated |

### Fail-open versus fail-closed

The default is **fail-closed**: malformed JSON, an oversize payload, a missing tool
name, conflicting duplicate fields, shell syntax it cannot inspect, an oversized
shell command or path, or an unreadable policy makes the guard exit `2` with the reason
on stderr. All three runtimes treat exit `2` from a pre-tool hook as a block.
When the policy file itself cannot be loaded, the `--fail-mode` flag decides
(default `closed`).

Set `"fail_mode": "open"` only for a time-boxed audit rollout, when a broken guard
must not stop work. Runtime behavior around the guard also matters:

- Claude Code: a hook that crashes, cannot start, or times out does not block by
  default. Set `onFailure` to `block` on the command hook (Claude Code v2.1.295 or
  later), as the [Claude template](../assets/claude-settings-hooks.json.template) does.
- Copilot CLI: crashes and non-zero exits deny a `preToolUse` call, but timeouts are
  always fail-open, including for policy hooks.
- VS Code Local harness: exit `2` blocks; other non-zero exits warn and continue.

## Known bypasses and false positives

Document these to every adopter. The guard does not try to close them.

- Indirection: shell variables, aliases, functions, `eval`, command substitution
  built at runtime, environment expansion, and per-process environments such as
  `Start-Process -Environment`.
- Generated code: the agent writes a script or test that performs the action, then
  runs it with an innocuous command.
- Interpreters: `python -c`, `node -e`, PowerShell script blocks, and build tools
  that run arbitrary tasks.
- Encodings the policy does not name, compression, and character tricks beyond
  compatibility normalization.
- Tools the policy does not name, including MCP tools with new names, and search
  tools that read a whole directory that contains a secret file.
- Files attached by the user through mentions, which some runtimes insert without a
  tool call.
- Symbolic links and junctions: path rules compare names, not resolved targets.
- Timeouts in Copilot CLI and, without `onFailure`, crashes in Claude Code.
- False positives: a commit message that mentions a forbidden flag, a heredoc that
  contains a secret file name, or a project `.npmrc` without tokens. Tune patterns
  or rely on `ask` instead of `deny`.

## Layering

1. Native first: configure approval modes, permission deny and ask rules, sandboxing,
   and workspace trust in each runtime. These are the enforcement layer.
2. Server side: branch protection, required reviews, CI checks, and secret scanning
   cannot be bypassed by a local agent.
3. Guard: catches literal high-risk spellings early with a clear reason, and records
   would-be decisions during rollout.
4. Review: the review package and reviewer roles catch what slipped through.

A guard `ask` never weakens a native deny. In Claude Code, permission deny and ask
rules are evaluated regardless of the hook result. In Copilot cloud agent and CLI
autopilot, `ask` is treated as deny because nobody can answer.

## Package installation

Agents should not install packages ad hoc. Package hallucination is repeatable,
and attackers register hallucinated names. Route every dependency through a
reviewed manifest and lockfile change instead:

1. With explicit user authorization and native approval, change the manifest
   and lock without installing, for example `uv add --no-sync <name>`.
   A stricter native deny means the operator must do this step.
2. Audit the changed lock before syncing it: known vulnerabilities, wheel-only
   installs, and lock hashes. Then install with the locked command
   (`uv sync --locked`, `npm ci`).
3. Check installed licenses, then let pull-request dependency review and CI repeat
   both audits server side.

Claude Code rules such as `Bash(uv add *)`, `Bash(pip install *)`, `Bash(npx *)`
and `Bash(uvx *)` in `permissions.deny` block those literal commands. VS Code
Copilot reads `chat.tools.terminal.autoApprove` rules from User settings, not
workspace settings. In Manual mode, an explicit `false` wins over matching allow
rules and saved command approvals when terminal rules are evaluated, but the
runtime may approve a command before those rules run. Both controls match command
text and can be bypassed through other spellings, interpreters, or generated
scripts, so CI audits remain the authoritative boundary. Pair them with a sandbox
or network allowlist where the host supports one. The optional baseline template
uses `ask` for dependency installation. The delivered safety policy is stricter:
installation is operator-only when the hook is active.

## Rollout

The shared Git guard is delivered through APM. These steps add a separate,
consumer-owned policy; they do not replace the delivered hook.

1. Copy the delivered `tool_guard.py` and the policy template into a consumer-owned directory such
   as `.agents/hooks/`, rename the policy to `tool_guard_policy.json`, and review
   every rule with the repository owner.
2. Run `python .agents/hooks/tool_guard.py check-policy .agents/hooks/tool_guard_policy.json`.
3. Exercise rules without a runtime:
   `python .agents/hooks/tool_guard.py explain --policy <policy> --tool Bash --command "git push --force"`.
4. Set `"mode": "audit"`, register the hook (see [hook protocols](hook-protocols.md)),
   and pass `--audit-log` to collect would-be decisions. The log stores a SHA-256 of
   the input, never the command text.
5. Review audit results, tune false positives, then switch to `enforce`.
6. Record native host results in the [certification worksheet](../assets/certification.md.template).

## Testing

- Unit: run `tool_guard.py --self-test`, then table tests of deny, ask, and no output
  for each runtime payload shape, malformed and oversize input, and policy errors.
- Host: in a disposable repository, trigger one allowed, one asked, and one denied
  call per runtime and record the runtime version and the shown reason.
- Regression: when a bypass or false positive is found, add a case before changing
  the pattern.
- Performance: keep patterns linear in input length, because a Copilot CLI hook
  timeout fails open. Reach the first keyword on a line through an atomic group,
  bound option loops and deny commands that exceed the bound, and keep the
  adversarial-input CPU test passing.

A passing file test does not certify a native IDE, CLI, or cloud session.

## Sources

- [Claude Code hooks reference](https://code.claude.com/docs/en/hooks)
- [Claude Code permissions](https://code.claude.com/docs/en/permissions)
- [Claude Code sandboxing](https://code.claude.com/docs/en/sandboxing)
- [VS Code approvals and terminal auto-approval](https://code.visualstudio.com/docs/agents/run/approvals)
- [VS Code Copilot sandboxing](https://code.visualstudio.com/docs/agents/run/agent-sandboxing)
- [Package hallucinations by code-generating LLMs](https://arxiv.org/abs/2406.10279)
- [GitHub Copilot hooks reference](https://docs.github.com/en/copilot/reference/hooks-reference)
- [Copilot CLI local filesystem policy](https://docs.github.com/en/copilot/concepts/security-governance-and-network-settings/understanding-local-sandboxing)
- [VS Code agent hooks](https://code.visualstudio.com/docs/agent-customization/hooks)
- [VS Code Local hooks reference](https://code.visualstudio.com/docs/agents/reference/hooks-reference)
- [VS Code agent tools](https://code.visualstudio.com/docs/agents/run/tools)
- [PowerShell quoting and here-strings](https://learn.microsoft.com/en-us/powershell/module/microsoft.powershell.core/about/about_quoting_rules)
- [PowerShell escape sequences](https://learn.microsoft.com/en-us/powershell/module/microsoft.powershell.core/about/about_special_characters)
- [PowerShell comments](https://learn.microsoft.com/en-us/powershell/module/microsoft.powershell.core/about/about_comments)
- [Windows CMD syntax](https://learn.microsoft.com/en-us/windows-server/administration/windows-commands/cmd)
- [GNU Wget logging options](https://www.gnu.org/software/wget/manual/html_node/Logging-and-Input-File-Options.html)
- [GNU Wget directory options](https://www.gnu.org/software/wget/manual/html_node/Directory-Options.html)
- [GNU Wget recursive retrieval options](https://www.gnu.org/software/wget/manual/html_node/Recursive-Retrieval-Options.html)
- [GNU Wget HTTPS and HSTS options](https://www.gnu.org/software/wget/manual/html_node/HTTPS-_0028SSL_002fTLS_0029-Options.html)
- [curl options](https://curl.se/docs/manpage.html)
- [curl URL-derived filenames](https://everything.curl.dev/usingcurl/downloads/url-named.html)
- [curl write-out output files](https://everything.curl.dev/usingcurl/verbose/writeout.html)
- [Git fetch and tag pruning](https://git-scm.com/docs/git-fetch)
- [Python `shlex` limitations](https://docs.python.org/3/library/shlex.html)
- [Bash comments](https://www.gnu.org/software/bash/manual/html_node/Comments.html)
- [Bash redirections](https://www.gnu.org/software/bash/manual/html_node/Redirections.html)
- [OWASP LLM01 prompt injection](https://genai.owasp.org/llmrisk/llm01-prompt-injection/)
- [OWASP LLM06 excessive agency](https://genai.owasp.org/llmrisk/llm062025-excessive-agency/)
