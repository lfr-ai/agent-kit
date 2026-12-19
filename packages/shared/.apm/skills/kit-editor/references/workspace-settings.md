# Workspace, folder and user settings

VS Code merges settings from several scopes. Commit only what every
contributor needs to build, test and read the repository the same way; keep
personal taste in user settings.

## Scope and precedence

From lowest to highest precedence:

| Scope | File | Owner | Commit it? |
| --- | --- | --- | --- |
| Default | built in | VS Code and extensions | no |
| User | `settings.json` in the user profile | the developer | no |
| Remote / profile | per remote host or named profile | the developer | no |
| Workspace | `.vscode/settings.json` or the `settings` block of a `.code-workspace` file | the repository | yes, when shared |
| Workspace folder | `<folder>/.vscode/settings.json` inside a multi-root workspace | the folder's owner | yes |
| Language-specific | `"[python]": { ... }` blocks at any scope | as above | as above |
| Policy | set by an administrator | the organization | no |

Every language-specific scope (user, remote, workspace, folder) overrides every
plain scope for files of that language, so a personal `"[python]"` block in
user settings beats a plain workspace `editor.formatOnSave`. Put shared
formatter choices inside a language block in the workspace file. Policy values
always win. Primitive and array values are replaced by the higher scope; object
values such as `files.exclude` are merged key by key. Check the effective value
with **Preferences: Open Settings (UI)**, which marks where a value was
modified, rather than reasoning about merge order by hand.

Some settings are machine- or application-scoped (for example terminal shell
paths, proxy settings, update channels and most telemetry settings). VS Code
ignores them in workspace files. Do not commit them and do not rely on them
from a repository.

## What belongs in the workspace file

Commit settings that change **what the tools produce** or **which files they
see**, so every contributor and agent gets the same result:

- Formatter selection and format-on-save per language, matching the
  repository's formatter configuration file (the tool's own config remains the
  source of truth; the editor only points to it).
- `files.exclude`, `search.exclude` and `files.watcherExclude` for virtual
  environments, dependency folders, build output and caches.
- `files.eol`, `files.insertFinalNewline` and `files.trimTrailingWhitespace`
  when the repository has a line-ending rule.
- Test discovery settings (for example the Python test framework and its
  arguments) that mirror the declared test runner.
- Agent features that read repository instruction files, kept consistent with
  the repository's chosen entry files. AGENTS.md and skill discovery are on by
  default in VS Code, so do not repeat them; only set a discovery key to turn
  something off.
- Shared interaction defaults when the repository requires real user decisions:
  use the object `"chat.defaultConfiguration": {"mode": "interactive"}` (not a
  dotted `chat.defaultConfiguration.mode` key) and `chat.autoReply: false`
  without setting `approvals`. These deliberate overrides prevent inherited
  unattended defaults; they do not switch a running Autopilot session. The
  auto-reply key is experimental: verify it against the installed host.

Keep out of the workspace file:

- Themes, fonts, zoom, minimap, cursor style and other personal preferences.
- Interpreter or SDK absolute paths; use a relative virtual-environment path
  only when the repository's bootstrap command always creates it there.
- Credentials, tokens, endpoints that identify a person, and proxy settings.
- Settings for extensions the repository does not recommend.

The starting point is the [settings template](../assets/settings.json.template).
Merge it into an existing file key by key; never overwrite a contributor's
workspace file wholesale.

### Adopt the Copilot question defaults

Edit `.vscode/settings.json` in a single-folder workspace, or the `settings`
object of the `.code-workspace` file in a multi-root window. In the existing
`chat.defaultConfiguration` object, change only `mode` to `"interactive"`;
keep any `approvals` and other members. Set `chat.autoReply` to `false` and fold
any dotted `chat.defaultConfiguration.*` entries into the object without
changing their intentional values. Do not copy the whole template or rewrite
user settings. Installation and updates through APM do not apply this edit.

Run the [read-only checker](../assets/check_chat_settings.py) with Python 3.13+
from the consumer root. In these examples `SKILL` is the installed `kit-editor`
directory:

```text
python SKILL/assets/check_chat_settings.py
python SKILL/assets/check_chat_settings.py project.code-workspace
```

The checker reads strict JSON only and can be added to the existing verification
workflow after checkout or APM installation. If the file uses JSON with
comments or trailing commas, verify the keys in VS Code instead of rewriting
the file just to run the check. Open a new Agent-mode chat and confirm a harmless
question waits for a real answer; checking a file does not exercise the host.

### Watch and search exclusions

The template excludes dependency trees, `.tox`, Terraform providers, coverage
and test caches from watching and search. `files.exclude` only hides Explorer
entries; it is not a substitute for watcher exclusions. Extensions may own
additional watchers, and none of these settings stops cloud sync or antivirus
scanning. Keep active checkouts on local, non-synced storage. Diagnose recurring
load with [Process Explorer and extension bisect](https://github.com/microsoft/vscode/wiki/Performance-Issues)
before disabling an extension. Do not disable Defender or change organizational
sync policy as part of editor setup.

The Python example uses the repository environment for Ruff and ty, with
`python.languageServer: "None"` to avoid a second Python language server.
Keep rules in `ruff.toml` and `ty.toml`, not duplicated editor arguments.
Remove the Python-specific keys and language block for non-Python projects.
The commit-message example drafts Conventional Commits from the staged diff;
it does not authorize staging or committing.

The template keeps one block per group, in this order, and a repository adds
its own keys inside the matching group:

| Group | Template keys | Purpose |
| --- | --- | --- |
| Python | `python.languageServer`, `python.defaultInterpreterPath` | Repository environment, no second language server |
| Ruff and ty | `ruff.*`, `ty.*` | `ruff.toml` wins over editor options; ty checks the whole workspace |
| Editor | `editor.formatOnSave` | Run deterministic formatters on save |
| Language blocks | `[python]`, `[json]`, `[jsonc]`, `[yaml]`, `[toml]`, `[markdown]` | One recommended formatter per language, overriding personal choices; Markdown keeps trailing spaces because they are hard line breaks |
| Files | `files.watcherExclude` | Bound file watching |
| Agents | `chat.*`, `github.copilot.*` | Claude entry file off, MCP servers start manually, commit drafts |
| Search | `search.exclude` | Text search skips generated trees |

Do not commit values that equal the VS Code or extension default unless an
intentional shared policy requires overriding inherited user configuration,
such as the interactive question defaults above. Ruff and ty
already load the environment's binaries by default (`importStrategy`
`fromEnvironment`). Indentation and encoding belong to EditorConfig.

## JSON with comments

`settings.json`, `tasks.json`, `launch.json`, `keybindings.json` and
`extensions.json` are parsed as JSON with comments and trailing commas. Other
tools that read the same files (linters, scripts, the
[task wiring checker](../assets/check_task_wiring.py)) may be stricter.
Prefer strict JSON in committed files unless a comment explains a non-obvious
choice, and keep the templates in this skill strict so any parser can read them.

## Multi-root workspaces

A `.code-workspace` file lists several folders and can carry `settings`,
`launch`, `tasks` and `extensions` blocks of its own:

```json
{
  "folders": [
    {"path": "services/orders"},
    {"path": "services/invoices"},
    {"path": "docs", "name": "Documentation"}
  ],
  "settings": {"files.insertFinalNewline": true},
  "extensions": {"recommendations": ["editorconfig.editorconfig"]}
}
```

Rules that avoid surprises:

1. Resource-scoped settings (formatter, exclusions, language blocks) belong in
   each folder's `.vscode/settings.json`; window-scoped settings belong in the
   `.code-workspace` file. VS Code ignores window-scoped settings in folder files.
2. `${workspaceFolder}` in a folder's `tasks.json` resolves to that folder.
   In the `.code-workspace` file use `${workspaceFolder:Name}` to target one
   folder explicitly.
3. Each folder keeps its own Taskfile and its own tasks file; do not route one
   folder's tasks through another folder's paths.
4. Commit the `.code-workspace` file only when the folder layout is stable and
   shared. Otherwise document the folder list and let contributors create their
   own workspace file.
5. Workspace trust is per folder set. Restricted mode disables tasks, debugging
   and many extensions; do not instruct contributors to trust a repository they
   have not reviewed.

## Profiles and settings sync

Profiles and Settings Sync move **user** state between machines. They never
replace committed workspace settings, and a repository must work for a
contributor whose profile has none of your personal settings. Test a new
workspace setting in a fresh profile (**Profiles: New Profile**, empty) before
calling it complete.

## Review checklist

- Every committed key changes output, visibility or shared tooling; nothing is
  cosmetic.
- No machine-scoped key, absolute path, credential or personal identifier.
- Exclusions cover dependency folders, virtual environments and build output.
- Formatter and linter choices match the recommended extensions and the
  repository's tool configuration.
- In a multi-root workspace, resource settings live in folder files and
  window settings in the workspace file.
- The effective value was checked in the Settings UI for one file per language.

## Sources

- [User and workspace settings](https://code.visualstudio.com/docs/configure/settings)
- [Multi-root workspaces](https://code.visualstudio.com/docs/editing/workspaces/multi-root-workspaces)
- [Workspace trust](https://code.visualstudio.com/docs/editing/workspaces/workspace-trust)
- [Profiles](https://code.visualstudio.com/docs/configure/profiles)
- [Settings Sync](https://code.visualstudio.com/docs/configure/settings-sync)
