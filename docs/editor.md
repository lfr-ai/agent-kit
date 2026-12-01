# VS Code workspace setup

Open the repository root as a single-folder workspace. The committed
[settings](../.vscode/settings.json), [tasks](../.vscode/tasks.json),
[debug configurations](../.vscode/launch.json),
[extension recommendations](../.vscode/extensions.json) and
[MCP servers](../.vscode/mcp.json) are the shared editor entry points. They do
not replace the repository verification gate (`task verify`).

## Start

1. Review the repository before granting Workspace Trust.
2. Install the recommended extensions you need; recommendations never install or
   disable anything. The dev container installs the same list except the
   host-side PowerShell and Dev Containers extensions.
3. Run **Tasks: Run Task > Bootstrap locked environment** (`task bootstrap`;
   what it does: [PROJECT.md](../PROJECT.md#commands)). Do not bypass its audit
   with a direct sync.
4. Run **Python: Select Interpreter** and pick the root `.venv`.
5. Use **Run Build Task** for `task verify` and **Run Test Task** for all tiers.
   The **Check** task runs the fast inner loop (`task check`), which rewrites
   formatting before types and fast tests.
   Other tasks: [developer tooling](devtools.md#entry-points).

## Dev container

The [Dockerfile](../.devcontainer/Dockerfile) pins the Python 3.13 (Debian
trixie) base image by digest.
[Dev container settings](../.devcontainer/devcontainer.json) select Features and
set tool versions: uv, Task and Bun match the CI pins, and Node.js is pinned to
26.13.1 (CI does not pin Node.js). The container runs `task bootstrap` as its
`updateContentCommand`. The generated
[Feature lock](../.devcontainer/devcontainer-lock.json) pins the Feature
artifacts, not the versions of tools they install. Review both when a Feature
changes, and regenerate the lock through Dev Containers tooling rather than
editing digests by hand. Rebuild the container to pick up either kind of change.

The Docker-outside-of-Docker Feature gives container processes access to the
host's Docker engine for container-based tooling. Treat this as a trusted
development environment, not a sandbox for untrusted code.

## Workspace contract

The five workspace files are strict JSON. VS Code requires the `settings.json`
filename; renaming it to `settings.jsonc` breaks discovery.

| Area | Contract |
| --- | --- |
| Python and tests | Root `.venv` and root test discovery; no fixed Unix executable |
| Ruff | Environment binary; the native server is the extension default (`ruff.nativeServer` is deprecated and forbidden); `ruff.toml` is authoritative |
| Types | ty reads `ty.toml`; Mypy, Pylance and Pyright are unwanted recommendations |
| Formatting | Ruff for Python, built-in JSON, declared YAML/TOML/Markdown/Bicep/Terraform providers, explicit ShellCheck actions |
| Files | LF, final newlines and whitespace trimming agree with EditorConfig; UTF-8 and Python indentation are left to the VS Code default and EditorConfig |
| Templates | `*.<ext>.template` associations select the target language and its formatter; Copier `*.jinja` files take the Jinja extension's `jinja-*` languages, which have no formatter |
| Pipelines | Delivery Azure DevOps templates use the `azure-pipelines` language |
| Visibility | Exclude environments, builds, caches and `.terraform`; skill mirrors leave text search but stay watched |
| Agents | Native discovery of `AGENTS.md` and skills is left on; `chat.useClaudeMdFile` is set to `false`, and the gate rejects a workspace that disables discovery or enables `chat.useClaudeHooks` |
| Approval rules | The workspace ask rules in `chat.tools.terminal.autoApprove` cover the Local terminal only; Copilot sessions read these rules from [User settings](#user-level-settings) |
| Personal settings | Shell paths, themes and UI preferences are not imported |
| Git, plugins, MCP | No smart commits, marketplace activation, automatic approvals, MCP auto-start or extension-bundled MCP servers |

Code actions name Ruff's fix and import providers. If an output channel reports
a bundled-version fallback, run bootstrap first. Do not copy tool options into
settings when the tool configuration owns them.

### Settings groups

`settings.json` keeps one block per group, in this order. The
[kit-editor template](../packages/shared/.apm/skills/kit-editor/assets/settings.json.template)
and the [starter workspace](../packages/starter/template/.vscode/settings.json)
reuse the same order without the repository-specific entries; the workspace
test checks the shared order and that every formatter has a recommended
provider.

| Group | Keys | Why it is shared |
| --- | --- | --- |
| Python and tests | `python.*` | Interpreter, no second language server, pytest discovery |
| Terminal environment | `terminal.integrated.env.*` | `AGENT_KIT_DIR` for repository scripts (repository only) |
| Ruff and ty | `ruff.*`, `ty.*` | Locked environment binaries and file-based configuration |
| Editor | `editor.formatOnSave`, `editor.rulers` | Deterministic formatters run on save; the ruler marks Ruff's 88 columns |
| Language blocks | `[language]` | One formatter per language, overriding personal formatter choices |
| Files | `files.*` | Line endings, associations, read-only mirrors, Explorer and watcher exclusions |
| Extension tooling | `yaml.*`, `terraform.*` | Schema detection and Terraform validation (repository only) |
| Agents | `chat.*`, `github.copilot.*` | Discovery deviations, MCP start-up, terminal deny-list, commit drafts |
| Search | `search.exclude` | Text search also skips `.terraform` and the skill mirrors; it already skips everything in `files.exclude` |

Values that equal the VS Code or extension default are not set. The native gate
fails only when a workspace overrides one of the defaults it relies on: the
`fromEnvironment` import strategy of Ruff and ty, disabled unittest discovery,
the disabled Terraform extension MCP server, and disabled Claude hooks.

### Import grouping

Ruff's `I` rules own import sorting. Its standard-library, third-party,
first-party and relative-import sections already exist by default; listing
them again does not add enforcement. The toolkit's `ruff.toml` identifies its
three Python packages as first-party because they span multiple source roots.

Generated API projects also enable `I`. Ruff discovers their `app` package
under its default `src` directory, while the installed `platform_kit_runtime`
package is correctly third-party in those projects. Do not copy the toolkit's
first-party list into a consumer or maintain a list of every installed
third-party dependency. Add classification overrides only for a layout that
Ruff cannot infer. The [relocation tests](../tests/integration/starter/test_import_sorting.py)
exercise actual sorting for the toolkit and generated projects.

### Infrastructure authoring

The workspace and dev container recommend `ms-azuretools.vscode-bicep` for
Bicep, `hashicorp.terraform` for Terraform, `hashicorp.hcl` for plain HCL
syntax and `ms-azure-devops.azure-pipelines` for Azure Pipelines YAML, alongside
the existing Containers, GitHub Actions and YAML extensions. These are editor
integrations, not cloud provisioning or deployment automation. They do not
configure Azure identity, install the infrastructure command-line tools, or
activate hosted pipelines.

| Files | Language | Editor behavior |
| --- | --- | --- |
| `*.bicep`, `*.bicepparam` | `bicep`, `bicep-params` | Bicep extension formats on save |
| `*.tf`, `*.tftest.hcl` | `terraform`, `terraform-test` | Terraform extension formats whole files on save and validates |
| `packages/delivery/azure-devops/**/*.yml` | `azure-pipelines`, by association | YAML extension formats; Azure Pipelines extension validates |

`terraform fmt` formats whole files. The `terraform` binary must be on `PATH`;
otherwise formatting silently does nothing. Formatter blocks cover only the
Terraform file types this repository tracks; add `[terraform-vars]` or
`[terraform-mock]` with the same values when variable files or test mock files
are added. Plain `.hcl` has no formatter. Enhanced validation stays on by
default, and validate-on-save runs `terraform validate` for the open file,
which needs the CLI and a prior `terraform init`; nothing plans or applies.
Reference-count lenses stay off by default, and the language server, file
watcher and search skip `.terraform` directories.
The extension's own MCP server stays off by default; this workspace's MCP
servers are explicit and never auto-start, and the Terraform MCP server is an
[opt-in package](mcp-adoption.md#opt-in-servers).

The minimal Copier starter does not copy this repository's editor configuration.
Its [workspace settings](../packages/starter/template/.vscode/settings.json)
follow the [settings groups](#settings-groups) with portable values only: Ruff
for Python, the same language formatters (plus `[terraform-vars]` for its
variable files), LF line endings, and `**/.azuredevops/**/*.yml` associated with
`azure-pipelines`. It sets no `python.languageServer` because the starter has no
ty type checker, so Pylance, Pyright and Mypy are not marked unwanted there.
It generates its own recommendations from the service, project kind, CI and IaC
answers: Python/container tooling for the API, the GitHub Actions or Azure
Pipelines extension for the selected CI, Playwright/Vitest for frontend kinds,
and only the selected Bicep or Terraform extension. No-IaC omits both IaC
extensions.

## Canonical versus generated files

Author under root or package `.apm` directories. Mirrored `.agents/skills` and
`.claude/skills` are read-only and out of text search but visible and watched.
`uv.lock`, `apm.lock.yaml` and `bun.lock` are read-only but searchable.
`.coveragerc` stays visible; only `.coverage` and `coverage.xml` are hidden.
Read-only state and exclusions
are conveniences, not permissions; the repository gates remain authoritative.

## Debugging

| Configuration | Behavior |
| --- | --- |
| Debug current test file | pytest on the open file with `-n 0`, so breakpoints hit |

Debugging starts no servers or databases, opens no attach port, installs
nothing and publishes nothing.

## User-level settings

Personal preferences belong in VS Code **User** settings, not in this repository
(see [platform implementation](platform-implementation.md)). Keep them in your
private dotfiles (chezmoi-managed `settings.json` and `keybindings.json` under
`AppData/Roaming/Code/User/`) so a new machine starts with the same editor,
terminal and Copilot behavior. Never copy connection profiles, tenant or
subscription ids, or local paths into a shared file.

| Setting | Why it lives in User settings |
| --- | --- |
| `chat.tools.terminal.autoApprove` | Copilot reads these rules from User settings only. The workspace rules cover the Local terminal; a Copilot runtime can approve commands without evaluating terminal rules |
| `chat.tools.terminal.enableAutoApprove` | Defaults to `true`. Setting it to `false` disables terminal rules and saved command approvals, but does not force prompts for runtime-approved commands |
| `chat.permissions.default`, `chat.defaultConfiguration` | **Allow all** skips ordinary confirmations; managed policies and sandbox restrictions remain in force |
| `terminal.integrated.defaultProfile.windows` | `PowerShell` resolves PowerShell 7 when installed; no path to maintain |

The VS Code Local agent harness is deprecated and scheduled for removal in
February 2027; use the Copilot harness or Copilot CLI for new automation.

## Agent boundaries

AGENTS and skill discovery stay enabled. The workspace sets `chat.useClaudeMdFile`
to `false`, so VS Code does not load `AGENTS.md` a second time through the
`CLAUDE.md` import. Hook behavior across hosts is described in
[compatibility](compatibility.md#native-exceptions). MCP autostart is `never`. The workspace's Local terminal rules
request approval for package installers and runners (`pip install`, `uv add`,
`uvx`, `npx` and similar). Copilot uses User-level terminal rules and can approve
commands before those rules run; see [dependency security](dependency-security.md)
and [VS Code approvals](https://code.visualstudio.com/docs/agents/run/approvals).

The workspace sets no `chat.*FilesLocations` or `chat.agentSkillsLocations`
discovery setting, and the workspace test forbids them. VS Code's
[AI settings reference](https://code.visualstudio.com/docs/agents/reference/ai-settings)
(checked 2026-11-18) marks `chat.promptFilesLocations` (Local harness only,
which is scheduled for removal) and `chat.agentSkillsLocations` deprecated, and
lists `chat.instructionsFilesLocations` and `chat.agentFilesLocations` as
supported but not recommended because other clients do not inherit them; it no
longer lists `chat.modeFilesLocations`. Native `.github`, `.claude` and
`.agents/skills` locations are discovered by default. None of these settings is
an isolation boundary.

### Native discovery and menu

Every role renders as a flat file in `.github/agents/` and `.claude/agents/`.
VS Code scans only direct children of those folders, so a nested worker would
be undiscoverable ("Unknown agent ... will be ignored"). `agents:` entries match
the target's `name:` (case-sensitive), set to the role ID. Claude scans
recursively, but APM flattens file names, so flat output also avoids collisions.

Frontmatter by tier (checked 2026-11-03 against VS Code, GitHub Copilot and
Claude Code documentation):

| Tier | Copilot `tools` | Claude `tools` |
| --- | --- | --- |
| Verifier (analysis, review, check) | `read, search, execute, todo` | `Read, Grep, Glob, Bash` |
| Implementer | adds `edit` | adds `Edit, Write` |
| Coordinator | adds `agent`, plus an `agents:` list of workers | adds `Agent(a, b)` (main thread only) |

- Unknown Copilot tool names are dropped silently; omitting `tools` falls back
  to the picker's selection.
- `agents`, `handoffs` and `argument-hint` are unsupported by the github.com
  cloud agent.
- Primaries: `user-invocable: true`, `disable-model-invocation: true`. Workers:
  `user-invocable: false` (hidden but callable), `disable-model-invocation: false`.

The picker shows `kit-orchestrator` and `kit-debug`. Everything else
(`kit-devops-implementer`, `kit-infra-reviewer`, `kit-ddd`, `kit-sdd`,
`kit-deep-thinking`, `kit-test-author`, `kit-refactor`, ...) is a hidden worker.
All roles have an offline shell, which is not a sandbox. Canonical contract:
[native roles](../packages/shared/.apm/skills/kit-agent-runtime/references/native-roles.md).

No setting hides built-in or extension agents while keeping custom ones;
`chat.agent.enabled` disables agents entirely. To find an entry's source, use
**Configure Custom Agents** (hover) and **Chat > Diagnostics**. For an
extension agent, the operator may manage or disable that extension per
workspace; for a plugin, use the harness's plugin UI. This kit changes neither,
so a kit-only picker cannot be promised.

After source changes, run `python -m scripts.render_native` to audit drift,
then `--write`; reload the harness and test discovery and one worker call.
Configured servers are recorded in [MCP adoption](mcp-adoption.md).

## Verification and limits

Portable setup starts at the shared `kit-new-project` prompt: repository
hygiene, editor wiring, verification and setup docs through existing skills,
without installing a framework or changing user-global settings.
It then chains the standards prompts: `/kit-align-structure`,
`/kit-align-ordering`, `/kit-align-typing`, `/kit-align-docstrings`,
`/kit-centralize-cross-cutting`, `/kit-align-python-conventions`,
`/kit-align-tests`, `/kit-reduce-cognitive-load`, `/kit-align-consistency`,
`/kit-write-docs`, `/kit-align-agent-docs`.
The commit-message prompt and draft instruction use Conventional Commits and
never stage or commit.

Native contract checks pin interpreter, formatter/type-checker ownership, pytest
discovery and agent safeguards, and reject overrides of the defaults listed in
[settings groups](#settings-groups);
task-wiring checks compare every editor task with the Taskfile. Setting
identifiers and language IDs were checked on 2026-11-18 against the installed
VS Code 1.144.1 build and the extension manifests of Ruff 2026.96.0,
ty 2026.104.0, Python 2026.10.0, Even Better TOML 0.21.2, YAML 2.0.0,
HashiCorp Terraform 2.40.1, Bicep 0.49.2 and Azure Pipelines 1.261.1.
Ruff 2026.96.0 marks `ruff.nativeServer` deprecated (the native server is
always used), so the workspace omits it.
On 2026-11-19 every `chat.*`, `github.copilot.*`, `python.*`, `ruff.*`, `ty.*`,
`terraform.*` and `terminal.integrated.*` key in the workspace, the kit-editor
template and the starter was found again in the VS Code 1.144.1 workbench
bundle, its built-in extension manifests or the installed extension manifests
(ty 2026.108.0), and the omitted values above were confirmed as defaults there.
No built-in or installed-extension keybinding uses the kit-editor
`ctrl+k ctrl+alt+{v,t,l,r,x,d,p}` chords.
Settings stay grouped by namespace, and the `files.exclude`,
`files.watcherExclude` and `search.exclude` maps list shared patterns in one
order; the workspace test enforces both.
Terminal activation is not forced (`python-envs.terminal.autoActivationType` is
machine-scoped).

These checks do not certify save actions, debugging, hosted permissions or all
extensions. In a fresh profile, open each file type, run the tasks and debug
entries, and inspect **Chat: Open Customizations**. Multi-root users put
window-scoped settings in the workspace file.

## Primary sources

- [Custom
  agents](https://code.visualstudio.com/docs/agent-customization/custom-agents),
  [frontmatter
  reference](https://code.visualstudio.com/docs/agents/reference/custom-agent-file-reference),
  [subagents](https://code.visualstudio.com/docs/agents/run/subagents)
- [AI settings](https://code.visualstudio.com/docs/agents/reference/ai-settings), [settings and scopes](https://code.visualstudio.com/docs/configure/settings)
- [Agent-folder scan implementation](https://github.com/microsoft/vscode/blob/main/src/vs/workbench/contrib/chat/common/promptSyntax/utils/promptFilesLocator.ts#L660-L695)
- [Python settings](https://code.visualstudio.com/docs/python/settings-reference), [Python debugging](https://code.visualstudio.com/docs/python/debugging)
- [Ruff editor settings](https://docs.astral.sh/ruff/editors/settings/), [ty
  editors](https://docs.astral.sh/ty/editors/), [ty editor
  settings](https://docs.astral.sh/ty/reference/editor-settings/)
- [Terraform extension](https://github.com/hashicorp/vscode-terraform), [Bicep
  in VS
  Code](https://learn.microsoft.com/azure/azure-resource-manager/bicep/visual-studio-code),
  [Azure Pipelines
  extension](https://github.com/microsoft/azure-pipelines-vscode)
- [MCP
  servers](https://code.visualstudio.com/docs/agent-customization/mcp-servers),
  [agent
  skills](https://code.visualstudio.com/docs/agent-customization/agent-skills),
  [custom
  instructions](https://code.visualstudio.com/docs/agent-customization/custom-instructions)
