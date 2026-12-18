# Hook protocols for the pre-tool guard

Hook formats differ by runtime and change between versions. Treat this page as a
map to the official references below, and confirm the exact host version before
relying on any field. A shared file location does not mean a shared payload.

## Payloads the guard reads

| Runtime | Event key | Tool name | Tool input | Notes |
| --- | --- | --- | --- | --- |
| Claude Code | `hook_event_name: "PreToolUse"` | `tool_name`, for example `Bash`, `PowerShell`, `Read`, `Edit`, `Write` | `tool_input` object | File tool paths arrive absolute; on Windows with backslashes |
| VS Code Local harness (deprecated) | `hook_event_name: "PreToolUse"` | `tool_name` (Local tool names) | `tool_input` object | Inspect the agent debug logs for exact Local tool names and schemas |
| Copilot CLI, cloud agent, and VS Code Copilot harness, `preToolUse` | none | `toolName`, for example `bash`, `powershell`, `view`, `edit`, `create` | `toolArgs`, may be a JSON string | `timestamp` is a number in this shape |
| Copilot harness, PascalCase `PreToolUse` | `hook_event_name` | `tool_name` using Claude tool names | `tool_input` | Claude-style matcher semantics apply |

The guard collects strings from these input keys, case-insensitively, at any depth:

- Commands: `command`, `cmd`, `script`, `commandLine`, `command_line`.
- Paths: `file_path`, `filePath`, `file_paths`, `filePaths`, `path`, `paths`,
  `notebook_path`, `dirPath`, `dir_path`, `directory`, `target_file`, `old_path`,
  `new_path`, `source`, `destination`, `glob`, `include`, `uri`.
- Patches: `input`, `patch`, `diff` values contribute file names from
  `*** Add File:`, `*** Update File:`, `*** Delete File:`, and `*** Move to:` lines.

File contents in `content`, `new_string`, and similar fields are not scanned.
A payload that names the tool in both spellings with different values is rejected.

## Decisions the guard writes

The guard writes nothing for an unmatched call and exits `0`.

Claude Code and the VS Code Local harness (`--runtime claude` or `--runtime vscode`):

```json
{
  "hookSpecificOutput": {
    "hookEventName": "PreToolUse",
    "permissionDecision": "deny",
    "permissionDecisionReason": "tool-guard deny: git-readonly: ..."
  }
}
```

Copilot CLI, cloud agent, and VS Code Copilot harness (`--runtime copilot-cli`):

```json
{"permissionDecision": "ask", "permissionDecisionReason": "tool-guard ask: remote-publication: ..."}
```

With `--runtime auto` (the default), a payload with `toolName` or `toolArgs` gets
the Copilot shape and a payload with `tool_name` gets the `hookSpecificOutput`
shape. A Copilot PascalCase payload also uses snake_case, so it cannot be
distinguished reliably from Claude or Local by field names alone. For that
Copilot event, configure the standalone engine with `--runtime copilot-cli`;
the delivered launcher instead uses the native lowercase `preToolUse` event.
A shared file location does not guarantee identical tool names or behavior;
verify the selected host and version. VS Code's Local harness is deprecated in
favor of the Copilot harness.

## Exit codes across runtimes

| Guard exit | Claude Code | VS Code Local | Copilot `preToolUse` |
| --- | --- | --- | --- |
| `0` with JSON | Fields apply | Fields apply | Fields apply |
| `0` without output | Normal permission flow | Normal permission flow | Default behavior |
| `2` with stderr | Blocks; stderr goes to the model | Blocks; stderr goes to the model | Denies the call |
| Crash or other code | Non-blocking unless `onFailure: "block"`; valid JSON can still decide on other exit codes | Warning, continues | Denies the call |
| Timeout | Non-blocking unless `onFailure: "block"` | Not documented as blocking | CLI fails open; the VS Code Copilot harness was observed to report "hook errored" and deny every call |

Set every guard's timeout to 30 seconds (Copilot's `timeoutSec` maximum) and
keep the script fast: standard library only and no heavy imports. Time one call
after each change. A guard that occasionally exceeds its timeout in VS Code
blocks the whole session, not one command.

## Registering the hook

Copy the guard to a consumer-owned directory first; do not point a hook at a skill
installation directory, which is generated and may move.

- Copilot CLI, cloud agent, and VS Code Copilot harness: copy
  [copilot-hooks.json.template](../assets/copilot-hooks.json.template) to
  `.github/hooks/tool-guard.json`. The version-1 file uses `bash` and `powershell`
  command fields and `timeoutSec`. Cloud agent honors only `bash` or `command`.
  Check workspace trust and host discovery. The legacy VS Code Local harness also
  reads this location but requires `chat.useHooks` and a trusted workspace.
- Claude Code: merge
  [claude-settings-hooks.json.template](../assets/claude-settings-hooks.json.template)
  into `.claude/settings.json`. It uses shell form with quoted
  `${CLAUDE_PROJECT_DIR}` paths, a separate `powershell` command spelling the
  root as `$env:CLAUDE_PROJECT_DIR`, and `--runtime auto`, because Copilot hosts
  run this file too (see the next items). Do not switch it to exec form
  (`command` plus `args`): Copilot documents `args` only beside its own `exec`
  field, so it may start the bare interpreter with the payload on stdin. The
  template matches every tool with `*` and sets `onFailure: "block"` (Claude
  Code 2.1.295 or later; older versions ignore it).
- VS Code Local also reads `.claude/settings.json` only when `chat.useClaudeHooks`
  is on, and then ignores matchers. Register an additional guard in one place per
  harness to avoid running it twice.
- The Copilot harness also runs `.claude/settings.json` hooks (shown as "repo
  settings") and copies a `command`-only entry into both shells. On Windows,
  PowerShell cannot parse bash syntax, the hook errors, and a blocking guard then
  denies every tool call. Give each Claude guard its own `powershell` command.
  A consumer with both Copilot and Claude targets therefore runs the delivered
  Git guard twice per Copilot call; that cost is accepted so neither host is
  left unguarded. No Copilot setting turns this off: `chat.useClaudeHooks`
  applies only to the Local harness. The cloud agent reads only
  `.github/hooks/*.json`, so keep a Copilot-native registration that never
  references `.claude` or `CLAUDE_*`; deleting `.claude` must leave Copilot
  guarded. Copilot sets `CLAUDE_PROJECT_DIR` for these hooks (Copilot CLI
  1.0.114 changelog; observed in this repository's VS Code Copilot harness).
  For the PascalCase `PreToolUse` event it sends `tool_name` and `tool_input`,
  so `auto` writes the `hookSpecificOutput` shape, which that harness reads.
  Copilot payloads also carry `timestamp`, which Claude Code's lack; non-guard
  Claude hooks can exit 0 on it so Copilot does not act twice.
- On Windows, a bare `python` can resolve to a pyenv-win shim that outlasts the
  timeout or to the `WindowsApps` Store alias that exits 9009. Both templates
  therefore start with an inline launcher that skips those and otherwise falls
  back to the bare name.

The delivered Git guard is registered by APM from `git-guard.json`; these templates
are for an additional consumer-owned policy. Activate them only with their own tests.

APM deploys a hook command only when it names one package-contained script after
a plain interpreter, without shell expansion; it skips other entries with a
"not deployed" warning. The delivered `git-guard.json` therefore runs
`bash ./scripts/git_guard.sh` or
`powershell -NoProfile -ExecutionPolicy Bypass -File ./scripts/git_guard.ps1`
(`timeoutSec` 30, `onFailure: "block"`). Each launcher picks the first `python3`
or `python` that is neither a pyenv-win shim nor the `WindowsApps` alias and runs
`git_guard.py` beside it with the hook payload on standard input. If no usable
interpreter is on `PATH`, the launcher reports a block and exits 2. Hook scripts
are flat `.py`, `.policy`, `.sh` or `.ps1` files.
A Group Policy that enforces `AllSigned` blocks the unsigned `git_guard.ps1`
launcher. Supported Claude Code versions deny the call with
`onFailure: "block"`; Copilot CLI timeouts are not a fail-closed guarantee.

## Verifying a registration

1. `python .agents/hooks/tool_guard.py check-policy .agents/hooks/tool_guard_policy.json`
2. Pipe a synthetic payload of each shape into the `hook` subcommand and compare the
   output with the tables above.
3. In each runtime, run one harmless command, one non-Git `ask` command (for
   example `npm publish`), and one denied Git mutation (for example `git push`)
   in a disposable repository. Record host version and shown reason.
4. Rename the policy temporarily to confirm the failure path blocks as configured.

## Sources

- [Claude Code hooks reference](https://code.claude.com/docs/en/hooks)
- [GitHub Copilot hooks reference](https://docs.github.com/en/copilot/reference/hooks-reference)
- [VS Code agent hooks](https://code.visualstudio.com/docs/agent-customization/hooks)
- [VS Code customization migration](https://code.visualstudio.com/docs/agent-customization/migrate-customizations)
- [VS Code Local hooks reference](https://code.visualstudio.com/docs/agents/reference/hooks-reference)
