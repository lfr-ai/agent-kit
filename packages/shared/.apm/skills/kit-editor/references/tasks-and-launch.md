# Tasks as thin Taskfile wrappers, and launch configurations

The repository's task runner (here: [Task](https://taskfile.dev/) and its
`Taskfile.yml`) is the single source of truth for how to build, test, lint and
verify. Editor tasks only give those targets a button and a keybinding. When an
editor task embeds its own command line, CI and the editor drift apart and the
editor silently runs a different gate.

The Taskfile and its scripts define commands, prerequisites, ordering,
environment and failures. Terminal users, CI and agents run `task <target>`.
The VS Code task adapter defines labels, terminal presentation and the default
build and test selections. Change behavior in the Taskfile or owning script,
not in the launcher. Expose a useful subset of public targets rather than
mirroring every target. A public target should combine steps or enforce
meaningful defaults, prerequisites or safety checks. Leave standalone tool
commands to their owning CLI and keep workflow-only helpers internal.

## The wrapper contract

Every committed editor task that runs repository tooling should:

1. Use `"type": "process"` and `"command": "task"` so no shell interprets the
   arguments. Put shell logic in the Taskfile or its owning script.
2. Pass the Taskfile target first, for example `"args": ["verify"]`.
   An editor shortcut may select a documented mode with arguments after
   `--`. Tool flags that define the workflow itself belong in the Taskfile
   or its owning script, not in the editor task.
3. Leave `options.cwd` unset; VS Code then runs the task from the workspace
   folder, where the Taskfile lives.
4. Set the global `"problemMatcher": []` unless a task needs a matcher known
   to parse its output; task-level matchers override the default. A wrong
   matcher creates false problems, and no defined matcher can make VS Code
   prompt every run.
5. Use `group` only for the one default build task and the one default test
   task, so **Run Build Task** and **Run Test Task** are unambiguous.

The [workspace tasks template](../assets/tasks.json.template) follows this
contract for `verify`, `test`, `check` and `bootstrap`,
plus the read-only `pr -- status` and the operator-only `pr` from the
`kit-repository-setup` delivery helper.
Rename or remove entries so each label names a target the consumer's Taskfile
declares. Keep optional pull-request launchers only when the targets and
helper are present in the reviewed installation. APM supplies these files
as examples, not as active workspace configuration. Preserve Copier's
selection-aware launchers when adding an entry. Add `"detail"` so the
Run Task picker explains each entry, and give an
interactive target (a commit prompt, for example) `"focus": true` so the
terminal accepts input.

```json
{
  "label": "Verify",
  "type": "process",
  "command": "task",
  "args": ["verify"],
  "problemMatcher": [],
  "group": {"kind": "build", "isDefault": true}
}
```

### Native defaults, not arbitrary inheritance

The [VS Code task schema](https://github.com/microsoft/vscode/blob/main/src/vs/workbench/contrib/tasks/common/jsonSchema_v2.ts)
supports global `problemMatcher`, `presentation`, `command`, `args` and `options`.
It does **not** permit hoisting every repeated task field: global `type` accepts
only `shell`, and the `process` task schema requires its own `type` and `command`.
Keep these two properties on every process wrapper; never replace them with a
global `"type": "process"`. These contracts were checked against the installed
VS Code 1.144.1 schema and parser, not a live editor task execution.

The templates share the empty matcher globally. User tasks also share
`presentation.clear`; task-specific presentation fields merge with these defaults.
The workspace template keeps presentation local because the read-only
**PR: status** task uses the default shared terminal while the other tasks use
dedicated, cleared panels.

OS overrides apply to their own global or task definition first, then missing
task properties inherit global values. An explicit task command overrides even
a global OS command; it does not inherit global arguments. With an inherited
command, global arguments precede task arguments. Options inherit property by
property, so an empty task `options` object does not erase a global `cwd`.

### Check the wiring

The [task wiring checker](../assets/check_task_wiring.py) reads
`.vscode/tasks.json` (comments and trailing commas allowed) and `Taskfile.yml`
without third-party libraries and reports every runner target that the
Taskfile does not declare:

```text
python check_task_wiring.py --tasks .vscode/tasks.json --taskfile Taskfile.yml
.vscode/tasks.json:14: task 'Deploy' targets 'deploy', which the Taskfile does not declare
```

Behavior worth knowing:

- Only tasks of type `process` or `shell` whose command is the `task`
  executable are checked; `npm`, extension-provided and other tasks are ignored.
  Global command defaults and both global and task platform overrides
  (`windows`, `linux`, `osx`) are resolved before checking.
- Malformed explicit commands, arguments, options and platform objects are
  input errors, not permission to fall back to a valid global value. Commands
  and arguments must be strings; quoted-value objects are not supported by
  this checker. It is a wiring check, not a complete VS Code schema validator.
- Effective `options.cwd` must be unset or `${workspaceFolder}` for Task calls;
  another directory selects a Taskfile this check cannot verify. Valid task
  cwd overrides take precedence over global and global OS defaults.
- Flags are skipped, including the values of `--dir`, `--taskfile` and similar
  options. `NAME=value` variables and everything after `--` are not targets.
- A call without a target requires a `default` task, unless a listing flag such
  as `--list` is present.
- Targets in an included namespace (`docs:build` with `includes: docs:`) are
  accepted because the included file is not read; pass `--verify-includes` to
  fail them instead.
- Arguments built from editor variables such as `${input:target}` cannot be
  verified and are reported; pass `--allow-dynamic` to accept them.
- The Taskfile reader understands block-style top-level `tasks:` and
  `includes:` keys only. Flow-style top-level mappings are not read.
- Exit status is 0 when clean, 1 on findings and 2 when an input cannot be read.

Run `--self-test` once after copying the checker, then wire it into the
consumer's existing check runner (a Taskfile target or a pre-commit hook). It
proves target-name wiring, not that the targets succeed or all launchers
follow the wrapper contract. Check for direct tool commands and editor-only
overrides separately. The generic checker deliberately permits non-Task
entries, while the toolkit's coverage gate requires thin process wrappers.

Its output uses `path:line: message`, so a matcher can surface findings in the
Problems panel when it runs as an editor task:

```json
"problemMatcher": {
  "owner": "task-wiring",
  "fileLocation": ["relative", "${workspaceFolder}"],
  "pattern": {"regexp": "^(.*):(\\d+):\\s+(.*)$", "file": 1, "line": 2, "message": 3}
}
```

## Taskfile conventions

The editor is only as reliable as the Taskfile behind it. The Taskfile template
in `kit-verify-change` applies these conventions:

- Start with `# yaml-language-server: $schema=https://taskfile.dev/schema.json`
  so editors validate and complete the file.
- Follow the [Task style guide](https://taskfile.dev/docs/styleguide): main
  sections in order (`version`, `includes`, configuration, `vars`, `env`,
  `tasks`), blank lines between tasks, kebab-case names and `:` namespaces.
- Give every public target a `desc`, and add a `default` target that runs
  `'"{{.TASK_EXE}}" --list'`, so a bare `task` explains itself. Quote
  `{{.TASK_EXE}}` inside the command because the executable path can contain
  spaces.
- Keep one command per check and forward arguments with `{{.CLI_ARGS}}` after
  `--`; prefer a script over a multi-line command.
- Fail early with `preconditions` and a `msg` when a required tool is missing.
  Use `prompt` for destructive targets and `interactive: true` for targets
  that read from the terminal.
- Mark helpers `internal: true` instead of exposing them in `task --list`.
- Retain sequential `cmds` for audit-before-install and other ordered workflows;
  `deps` run in parallel. Keep intentional `--no-sync` versus syncing commands
  explicit rather than hiding the distinction behind a common command prefix.

## User-level tasks

**Tasks: Open User Tasks** creates a personal `tasks.json` that appears in
every workspace. The [user tasks template](../assets/user-tasks.json.template)
offers `Task: verify` and `Task: test` for repositories
that follow the same convention. User tasks must never assume a target exists:
keep them to conventional names and expect them to fail cleanly in a
repository without a Taskfile. They are personal and are not committed.

## Compound tasks and dependencies

Prefer a Taskfile target with `deps` or `cmds: [task: other]` over editor
`dependsOn`, so the composition also exists in CI. Use `dependsOn` only for
editor-only orchestration such as starting a watcher before a debug session,
and set `"dependsOrder": "sequence"` when order matters.

Background tasks (watchers, local servers) need `"isBackground": true` and a
problem matcher with a `background` pattern whose `beginsPattern` and
`endsPattern` match the tool's own output; otherwise a `preLaunchTask` waits
forever.

## Launch configurations

`launch.json` describes how to start or attach a debugger. Unlike tasks, a
launch configuration cannot be a thin wrapper around the Taskfile because the
debugger must own the process. Keep it close to the Taskfile instead:

- Use the same module or entry point and the same arguments as the matching
  Taskfile target. If the target needs setup (generated code, a local
  database), call that setup through `"preLaunchTask"` naming an editor task
  that wraps the Taskfile target.
- Leave `cwd` at its `${workspaceFolder}` default; never commit absolute paths
  or interpreter paths.
- Keep secrets out of `env`. Use `envFile` pointing to an ignored local file
  that each developer creates from a committed example without values.
- Attach configurations should bind to `127.0.0.1`, not all interfaces, and
  the debug server must be started only in local development.
- Name configurations by intent ("Python: pytest current file"), not by tool
  flags, and order them by frequency of use.

The [launch template](../assets/launch.json.template) contains debugpy
configurations for the current file, a package module, pytest on the current
file and attaching to a local debug server, plus a Node.js current-file
configuration. Replace `REPLACE_WITH_PACKAGE`, delete languages the repository
does not use and keep `justMyCode` false only where stepping into dependencies
is the point.

The Node configuration keeps js-debug's default
`skipFiles: ["<node_internals>/**"]`, which keeps single-stepping focused on
application code; set `"skipFiles": []` when investigating the runtime itself.

### Inputs and variables

`${input:id}` prompts the user through an `inputs` entry (`promptString`,
`pickString` or `command`). Inputs are convenient for launch arguments but make
tasks unverifiable; prefer one task per real target. Common predefined
variables: `${workspaceFolder}`, `${file}`, `${relativeFile}`,
`${fileDirname}`, `${env:NAME}` and `${config:setting.id}`.

## Failure and recovery

- **Task not found**: the label in a keybinding or `preLaunchTask` does not
  match a task label exactly; labels are case-sensitive.
- **`task` is not recognized**: the Task CLI is not on the `PATH` seen by the
  editor. Install it through the repository's bootstrap, then restart the
  editor so it inherits the new `PATH`.
- **Runs in the wrong folder**: an `options.cwd` override points elsewhere, or
  a multi-root workspace resolves `${workspaceFolder}` to another folder; set
  `options.cwd` to `${workspaceFolder:Name}`.
- **Problems panel fills with noise**: remove a guessed `problemMatcher` and
  use `[]` until a matcher is tested against real output.
- **Debugger starts before the build finishes**: the `preLaunchTask` is a
  background task without `endsPattern`, or the build is not a dependency.

## Sources

- [Tasks](https://code.visualstudio.com/docs/debugtest/tasks)
- [Tasks appendix (schema)](https://code.visualstudio.com/docs/reference/tasks-appendix)
- [Variables reference](https://code.visualstudio.com/docs/reference/variables-reference)
- [Debugging configuration](https://code.visualstudio.com/docs/debugtest/debugging-configuration)
- [Python debugging](https://code.visualstudio.com/docs/python/debugging)
- [Task usage](https://taskfile.dev/docs/guide)
- [Task style guide](https://taskfile.dev/docs/styleguide)
- [Taskfile schema](https://taskfile.dev/docs/reference/schema)
