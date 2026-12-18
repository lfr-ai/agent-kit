"""Validate this repository's explicit native adapter contract."""

from __future__ import annotations

from itertools import product
import json
from pathlib import Path
import runpy
import sys
from typing import TYPE_CHECKING

from jinja2 import StrictUndefined, TemplateError
from jinja2.sandbox import SandboxedEnvironment

from scripts.edit_feedback import CLAUDE_EDIT_TOOLS, COPILOT_EDIT_TOOLS

if TYPE_CHECKING:
    from collections.abc import Callable

_ROOT = Path(__file__).resolve().parent.parent.parent
_COMMAND = "uv run --locked --no-sync python scripts/session_context.py"
# Post-edit feedback is advisory: it adds findings to the context and never blocks.
_FEEDBACK_COMMAND = "uv run --locked --no-sync python -m scripts.edit_feedback"
# The answer guard returns a turn whose final message lacks the full answer.
_ANSWER_COMMAND = "uv run --locked --no-sync python -m scripts.answer_guard"
_ANSWER_GUARD = "scripts/answer_guard.py"
# The repository declares no APM packages, so it registers the shared git guard
# itself; the launcher reads either host's payload and fails closed.
_GIT_GUARD = "packages/shared/.apm/hooks/scripts/git_guard.py"
# Blocking Copilot hooks deny the call when their launcher fails, so stdlib-only
# guards run on the project interpreter directly: no lock check, no environment
# sync and no seconds of `uv run` startup on synced or slow disks. The isolated
# `uv run` fallback keeps a fresh clone without .venv from blocking every call.
_GUARD_FALLBACK = "uv run --no-project --offline --no-config python -I"


def _bash_launcher(script: str) -> str:
    """Return the POSIX shell launcher for a stdlib-only blocking hook script."""
    return (
        f"if [ -x .venv/bin/python ]; then .venv/bin/python -I {script}; "
        f"else {_GUARD_FALLBACK} {script}; fi"
    )


def _powershell_launcher(script: str) -> str:
    """Return the PowerShell launcher for a stdlib-only blocking hook script."""
    return (
        "if (Test-Path .venv/Scripts/python.exe) "
        f"{{ .venv/Scripts/python.exe -I {script} }} "
        f"else {{ {_GUARD_FALLBACK} {script} }}"
    )


_GIT_GUARD_BASH = _bash_launcher(_GIT_GUARD)
_GIT_GUARD_POWERSHELL = _powershell_launcher(_GIT_GUARD)
_ANSWER_GUARD_BASH = _bash_launcher(f"{_ANSWER_GUARD} copilot")
_ANSWER_GUARD_POWERSHELL = _powershell_launcher(f"{_ANSWER_GUARD} copilot")
# A blocking Claude hook must not depend on the session's working directory.
_CLAUDE_GIT_GUARD_COMMAND = (
    'py="$CLAUDE_PROJECT_DIR/.venv/Scripts/python.exe"; '
    '[ -x "$py" ] || py="$CLAUDE_PROJECT_DIR/.venv/bin/python"; '
    f'if [ -x "$py" ]; then "$py" -I "$CLAUDE_PROJECT_DIR/{_GIT_GUARD}"; '
    f'else {_GUARD_FALLBACK} "$CLAUDE_PROJECT_DIR/{_GIT_GUARD}"; fi'
)
# The Copilot harness also runs repository Claude hooks and copies a command-only
# entry into its PowerShell slot on Windows, where the bash text cannot parse and
# every tool call is denied as "hook errored".
_CLAUDE_GIT_GUARD_POWERSHELL = (
    '$py = "$env:CLAUDE_PROJECT_DIR/.venv/Scripts/python.exe"; '
    f'if (Test-Path $py) {{ & $py -I "$env:CLAUDE_PROJECT_DIR/{_GIT_GUARD}" }} '
    f'else {{ {_GUARD_FALLBACK} "$env:CLAUDE_PROJECT_DIR/{_GIT_GUARD}" }}'
)
# Autonomous Copilot modes render only this tool's summary as the final message.
_COPILOT_COMPLETION_MATCHER = "task_complete"
# Hosts spawn post-tool hooks after every tool unless a matcher limits them to the
# edit tools whose payloads the feedback script reads.
_COPILOT_EDIT_MATCHER = "|".join(COPILOT_EDIT_TOOLS)
_CLAUDE_EDIT_MATCHER = "|".join(CLAUDE_EDIT_TOOLS)
_SESSION_PYTHON = (".venv/Scripts/python.exe", ".venv/bin/python")
_HOOK_TIMEOUT_SECONDS = 30
_FEEDBACK_TIMEOUT_SECONDS = 30
# Dependencies change through a reviewed, audited lock; agents never install ad hoc.
_PACKAGE_INSTALL_DENY = [
    "Bash(pip install *)",
    "Bash(pip3 install *)",
    "Bash(python -m pip install *)",
    "Bash(python3 -m pip install *)",
    "Bash(pipx *)",
    "Bash(uv add *)",
    "Bash(uv pip install *)",
    "Bash(uv tool install *)",
    "Bash(uv tool run *)",
    "Bash(uvx *)",
    "Bash(npm install *)",
    "Bash(npm i *)",
    "Bash(npm exec *)",
    "Bash(npx *)",
    "Bash(pnpm add *)",
    "Bash(pnpm dlx *)",
    "Bash(yarn add *)",
    "Bash(yarn dlx *)",
    "Bash(bun add *)",
    "Bash(bunx *)",
]
# Git is read-only for agents. VS Code mirrors the guard's inspection allowlist
# exactly; the hook, the ruleset and the repository-scoped token remain the real
# boundary.
_GIT_READ_COMMANDS = ("diff", "status", "log", "show", "blame", "ls-files", "rev-parse")
_GH_READ_RESOURCES = (
    *("pr", "issue", "run", "release", "repo", "workflow", "label", "cache"),
    "ruleset",
)
_GH_READ_ACTIONS = ("view", "list", "diff", "checks", "status", "watch")
_GH_SEARCHES = ("repos", "issues", "prs", "code", "commits")
# A `gh` command's own arguments, up to the next `gh` (evaluated on its own), so
# scanning stays linear on long input.
_GH_SCAN = r"(?:(?!\bgh(?:\.exe)?(?![\w.]))[^\n])*"


def _gh_scan_until(command: str) -> str:
    """Scan to the next ``gh <command>``, which is checked for the same flags."""
    return rf"(?:(?!\bgh(?:\.exe)?(?![\w.])\s+{command})[^\n])*"


_GH_API_SCAN = _gh_scan_until(r"api(?=\s)")
# `gh api` stays a GET: a method other than GET, fields, input, headers or GraphQL
# (always POST) leave the allowlist. Short flags may be bundled, as in `-iX`.
# Letters are explicit for VS Code's case-sensitive matcher.
_GH_API_GET = (
    rf"api(?=\s)(?!{_GH_API_SCAN}\s(?:(?:-[a-zA-Z]*X|--method)(?:[=\s](?!\s*[gG][eE]"
    r"[tT](?:\s|$))|(?![=\s])(?![gG][eE][tT](?:\s|$)))|-[a-zA-Z]*[fFH]"
    r"|--(?:field|raw-field|input|header)(?:[=\s]|$)|graphql(?:\s|$)))"
)
# Same expressions as the guard's git-readonly and github-readonly rules; a test
# compares them with git-guard.policy.
_GIT_OUTSIDE_INSPECTION = (
    r"git(?:\.exe)?(?![\w.])(?!\s+(?:(?:--no-pager|--no-optional-locks)\s+)*"
    rf"(?:{'|'.join(_GIT_READ_COMMANDS)})(?:\s|$))"
)
_GH_OUTSIDE_INSPECTION = (
    rf"gh(?:\.exe)?(?![\w.])(?!\s+(?:(?:{'|'.join(_GH_READ_RESOURCES)})"
    rf"\s+(?:{'|'.join(_GH_READ_ACTIONS)})|search\s+(?:{'|'.join(_GH_SEARCHES)})"
    rf"|auth\s+status(?!{_gh_scan_until(r'auth\s+status')}\s(?:-[a-zA-Z]*t"
    r"|--show-token(?:[=\s]|$)))|"
    rf"{_GH_API_GET})(?:\s|$))"
)
# A Claude deny always beats an allow, so Claude cannot express the allowlist; it
# denies a maintained list of the usual mutation spellings instead.
_GIT_MUTATIONS = (
    *("add", "am", "apply", "bisect", "branch", "checkout", "cherry-pick", "clean"),
    *("commit", "config", "fetch", "filter-branch", "gc", "init", "maintenance"),
    *("merge", "mv", "notes", "prune", "pull", "push", "rebase", "reflog"),
    *("remote", "replace", "reset", "restore", "revert", "rm", "sparse-checkout"),
    *("stash", "submodule", "switch", "symbolic-ref", "tag", "update-index"),
    *("update-ref", "worktree", "-C", "-c", "--git-dir", "--work-tree"),
)
_GH_MUTATIONS = (
    *("alias", "api graphql", "auth login", "auth logout", "auth refresh"),
    *("auth setup-git", "auth switch", "auth token", "cache delete", "codespace"),
    *("config set", "extension", "gist", "label clone", "label create"),
    *("label delete", "label edit", "ruleset create", "ruleset delete"),
    *("issue close", "issue comment", "issue create", "issue delete", "issue develop"),
    *("issue edit", "issue lock", "issue reopen", "issue transfer"),
    *("pr checkout", "pr close", "pr comment", "pr create", "pr edit", "pr lock"),
    *("pr merge", "pr ready", "pr reopen", "pr review", "pr update-branch"),
    *("release create", "release delete", "release edit", "release upload"),
    *("repo archive", "repo clone", "repo create", "repo delete", "repo edit"),
    *("repo fork", "repo rename", "repo set-default", "repo sync", "repo unarchive"),
    *("run cancel", "run delete", "run rerun", "secret", "variable"),
    *("workflow disable", "workflow enable", "workflow run"),
)
_HTTP_WRITE_METHODS = tuple(
    spelling
    for method in ("post", "put", "patch", "delete")
    for spelling in (method, method.upper())
)
_GH_API_WRITE_OPTIONS = (
    *("-f ", "-F ", "--field", "--raw-field", "--input", "-H ", "--header"),
    *(
        f"{flag}{method}"
        for flag in ("-X ", "-X", "--method ", "--method=")
        for method in _HTTP_WRITE_METHODS
    ),
)
_VERSION_CONTROL_DENY = [
    *(f"Bash(git {command} *)" for command in _GIT_MUTATIONS),
    # Prefixed or reordered spellings of irreversible publication.
    "Bash(*git*push*--force*)",
    "Bash(*git*push* -f*)",
    "Bash(*git*push*--delete*)",
    "Bash(*git*push*--mirror*)",
    "Bash(*git*push*--tags*)",
    "Bash(*git*push* +*)",
    "Bash(*gh*pr merge*--admin*)",
    *(f"Bash(gh {command} *)" for command in _GH_MUTATIONS),
    # `gh api` reads stay available; these spellings send a write.
    *(f"Bash(gh api *{option}*)" for option in _GH_API_WRITE_OPTIONS),
    "Bash(gh auth status*-t*)",
    "Bash(gh auth status*--show-token*)",
]
# Remote hosts, clouds, clusters, registries and other forges follow the same
# operator-only rule as Git. The guard's remote-access, cloud-mutations,
# container-registry, package-publication and forge-readonly rules are
# authoritative; these are the usual spellings. Mutating HTTP requests stay
# guard-only because native rules cannot exempt loopback development endpoints.
_REMOTE_SHELLS = (
    *("ssh", "scp", "sftp", "mosh", "ssh-copy-id", "ssh-keyscan", "telnet"),
    *("ngrok", "devtunnel"),
)
# Listing loaded keys (`ssh-add -l`) and fingerprints (`ssh-keygen -l`) stays local
# and read-only; every other SSH key operation belongs to the operator. Same
# expression as the guard's remote-access exemption; a test compares them.
_SSH_KEY_TOOLS = ("ssh-add", "ssh-keygen")
_SSH_LOCAL_READS = (
    r"ssh-add(?:\.exe)?\s+-[lL]\s*$"
    r"|ssh-keygen(?:\.exe)?\s+-l[fEv]*(?:\s+(?:-[fEv]+|[^\s-]\S*))*\s*$"
)
_SSH_KEY_CHANGES = (
    *(f"ssh-add {option}" for option in ("-d", "-D", "-x", "-X", "-s", "-e", "-c")),
    *(f"ssh-add {prefix}" for prefix in ("~", "/", ".", "$", "-t")),
    *(f"ssh-keygen {option}" for option in ("-t", "-p", "-R", "-H", "-y", "-s")),
    *(f"ssh-keygen {option}" for option in ("-A", "-f", "-b", "-N", "-C", "-K")),
)
_AZ_MUTATIONS = (
    *("add", "assign", "cancel", "command invoke", "create", "create-for-rbac"),
    *("deallocate", "delete", "delete-batch", "deploy", "generate-sas"),
    *("get-access-token", "get-credentials", "import", "list-keys", "login"),
    *("logout", "publish", "purge", "remove", "reset", "restart", "run"),
    *("run-command invoke", "secret download", "set", "start", "stop", "update"),
    *("upload", "upload-batch"),
)
_TERRAFORM_MUTATIONS = ("apply", "destroy", "import")
# `az rest` and `az devops invoke` default to GET; a body, an input file or another
# method writes.
_AZ_HTTP_WRITES = (
    *("az rest *--body*", "az rest *-b *", "az rest *-b@*"),
    "az devops invoke *--in-file*",
    *(f"az rest *--method {method}*" for method in _HTTP_WRITE_METHODS),
    *(f"az rest *--method={method}*" for method in _HTTP_WRITE_METHODS),
    *(f"az rest *-m {method}*" for method in _HTTP_WRITE_METHODS),
    *(f"az rest *-m{method}*" for method in _HTTP_WRITE_METHODS),
    *(f"az devops invoke *--http-method {method}*" for method in _HTTP_WRITE_METHODS),
    *(f"az devops invoke *--http-method={method}*" for method in _HTTP_WRITE_METHODS),
)
# Options may be abbreviated (`--meth`) and short values glued (`-mput`, `-b@f`).
_NOT_GET = r"(?![gG][eE][tT](\s|$))\S"
_AZD_MUTATIONS = ("up", "provision", "deploy", "down")
_KUBECTL_MUTATIONS = ("apply", "create", "delete", "edit", "patch", "exec")
_HELM_MUTATIONS = ("install", "upgrade", "uninstall", "rollback")
_DEPLOY_MUTATIONS = (
    *(f"terraform {verb}" for verb in _TERRAFORM_MUTATIONS),
    *(f"azd {verb}" for verb in _AZD_MUTATIONS),
    *(f"kubectl {verb}" for verb in _KUBECTL_MUTATIONS),
    *(f"helm {verb}" for verb in _HELM_MUTATIONS),
)
_CONTAINER_ACTIONS = ("push", "login", "logout", "compose push", "system prune")
_CONTAINER_MUTATIONS = tuple(
    f"{engine} {action}"
    for engine in ("docker", "podman")
    for action in _CONTAINER_ACTIONS
)
_PUBLICATION_MUTATIONS = (
    *("npm publish", "pnpm publish", "yarn publish", "yarn npm publish"),
    *("bun publish", "npm login", "uv publish", "twine upload", "poetry publish"),
    *("cargo publish", "dotnet nuget push", "nuget push"),
)
_FORGE_CLIS = ("glab", "tea", "hub")
_FORGE_READ_RESOURCES = (
    *("mr", "pr", "pulls", "issue", "issues", "ci", "pipeline", "release"),
    *("releases", "repo", "repos"),
)
_FORGE_READ_ACTIONS = ("view", "list", "ls", "diff", "status")
_FORGE_MUTATIONS = (
    *("api", "approve", "auth", "checkout", "close", "comment", "create", "delete"),
    *("edit", "fork", "merge", "note", "reopen", "retry", "run", "update"),
)
_REMOTE_DENY = [
    *(f"Bash({command} *)" for command in _REMOTE_SHELLS),
    *(f"Bash({tool})" for tool in _SSH_KEY_TOOLS),
    *(f"Bash({change}*)" for change in _SSH_KEY_CHANGES),
    # A final ``:*`` is Claude's legacy trailing wildcard, so remote forms end in
    # ``*`` instead; host-only rsync targets stay guard-only.
    "Bash(rsync *@*:* *)",
    "Bash(rsync *rsync://*)",
    *(f"Bash(az {verb} *)" for verb in _AZ_MUTATIONS),
    *(f"Bash(az * {verb} *)" for verb in _AZ_MUTATIONS),
    *(f"Bash({write})" for write in _AZ_HTTP_WRITES),
    *(f"Bash({command} *)" for command in _DEPLOY_MUTATIONS),
    "Bash(*docker*--push*)",
    "Bash(*docker*--privileged*)",
    *(f"Bash({command} *)" for command in _CONTAINER_MUTATIONS),
    *(f"Bash({command} *)" for command in _PUBLICATION_MUTATIONS),
    *(f"Bash({cli} *{verb} *)" for cli in _FORGE_CLIS for verb in _FORGE_MUTATIONS),
]
# VS Code false rules always require approval; they are not a sandbox.
_PACKAGE_INSTALL_APPROVAL = {
    "/^(pip|pip3|pipx|uvx|npx|bunx)(\\s|$)/": False,
    "/^python[0-9.]*(\\.exe)?\\s+-m\\s+pip\\s+install\\b/": False,
    "/^uv\\s+(add|pip\\s+install|tool\\s+(install|run))\\b/": False,
    "/^(npm|pnpm|yarn|bun)\\s+(add|i|install|exec|dlx|x)\\b/": False,
}
# Every Git or GitHub CLI command outside the inspection allowlist prompts.
_VERSION_CONTROL_APPROVAL = {
    f"/^{_GIT_OUTSIDE_INSPECTION}/": False,
    f"/^{_GH_OUTSIDE_INSPECTION}/": False,
    # Anchored rules only check the first `gh`, so a quoted `gh api` cannot end
    # the scan before a later write flag.
    "/^gh(\\.exe)?\\s.*[^\\w.-]gh(\\.exe)?\\s+api\\s(.*\\s)?(-[a-zA-Z]*[XfFH]"
    "|--(method|field|raw-field|input|header))/": False,
}
_REMOTE_APPROVAL = {
    f"/^({'|'.join(_REMOTE_SHELLS)})(\\.exe)?(\\s|$)/": False,
    f"/^(?!{_SSH_LOCAL_READS})({'|'.join(_SSH_KEY_TOOLS)})(\\.exe)?(\\s|$)/": False,
    "/^rsync(\\.exe)?\\s(.*\\s)?(rsync:\\/\\/|([\\w.-]+@)?[\\w.-]{2,}:)/": False,
    # The az verb is the last word before the first option, as in the guard.
    f"/^az(\\.cmd|\\.exe)?(\\s+[^\\s-]\\S*)*?\\s+({'|'.join(_AZ_MUTATIONS)})"
    "(\\s+-|\\s*$)/": False,
    f"/^az(\\.cmd|\\.exe)?\\s+rest\\s(.*\\s)?((--m\\w*(\\s+|=)|-m\\s*){_NOT_GET}"
    "|--?b)/": False,
    f"/^az(\\.cmd|\\.exe)?\\s+devops\\s+invoke\\s(.*\\s)?(--ht[\\w-]*(\\s+|=){_NOT_GET}"
    "|--i[\\w-]*(\\s|=|$))/": False,
    **{
        f"/^{tool}(\\.exe)?(\\s+-\\S+)*\\s+({'|'.join(verbs)})(\\s|$)/": False
        for tool, verbs in (
            ("terraform", _TERRAFORM_MUTATIONS),
            ("azd", _AZD_MUTATIONS),
            ("kubectl", _KUBECTL_MUTATIONS),
            ("helm", _HELM_MUTATIONS),
        )
    },
    f"/^(docker|podman)(\\.exe)?(\\s+-\\S+)*\\s+({'|'.join(_CONTAINER_ACTIONS)})"
    "(\\s|$)/": False,
    "/^(docker|podman)(\\.exe)?\\s(.*\\s)?(--push|--privileged)(\\s|=|$)/": False,
    "/^(npm|pnpm|yarn|bun)(\\.exe|\\.cmd)?(\\s+-\\S+)*\\s+(npm\\s+)?(publish|login)"
    "(\\s|$)/": False,
    "/^(uv|poetry|cargo)(\\.exe)?\\s+publish(\\s|$)/": False,
    "/^(twine|(dotnet\\s+)?nuget)(\\.exe)?\\s+(upload|push)(\\s|$)/": False,
    f"/^({'|'.join(_FORGE_CLIS)})(\\.exe)?(?![\\w.-])(?!\\s+"
    f"({'|'.join(_FORGE_READ_RESOURCES)})\\s+({'|'.join(_FORGE_READ_ACTIONS)})"
    "(\\s|$))/": False,
}
_TERMINAL_APPROVAL = {
    **_PACKAGE_INSTALL_APPROVAL,
    **_VERSION_CONTROL_APPROVAL,
    **_REMOTE_APPROVAL,
}
# Documented defaults the workspace relies on but never restates: only a value that
# differs from the default is a finding.
_VSCODE_DEFAULTS = {
    "chat.useAgentSkills": True,
    "chat.useAgentsMdFile": True,
    # Ruff and ty must run the locked versions from the project environment.
    "ruff.importStrategy": "fromEnvironment",
    "ty.importStrategy": "fromEnvironment",
    "python.testing.unittestEnabled": False,
    # MCP servers are explicit opt-in packages; extensions must not add their own.
    "terraform.mcp.server.enable": False,
}
_VSCODE_TOOLCHAIN = {
    "python.defaultInterpreterPath": "${workspaceFolder}/.venv",
    "python.languageServer": "None",
    "python.testing.pytestEnabled": True,
    "ruff.configurationPreference": "filesystemFirst",
    "ty.diagnosticMode": "workspace",
    "chat.useClaudeMdFile": False,
    "chat.mcp.autostart": "never",
    "chat.tools.terminal.autoApprove": _TERMINAL_APPROVAL,
}

_WORKSPACE_SETTINGS = ".vscode/settings.json"
_INTERACTION_SETTINGS_FILES = (
    _WORKSPACE_SETTINGS,
    "packages/shared/.apm/skills/kit-editor/assets/settings.json.template",
)
_STARTER_SETTINGS = "packages/starter/template/.vscode/settings.json.jinja"
_DEFAULT_CHAT_CONFIGURATION = "chat.defaultConfiguration"
_CHAT_CHECKER = (
    _ROOT / "packages/shared/.apm/skills/kit-editor/assets/check_chat_settings.py"
)


def _differs(value: object, expected: object) -> bool:
    """Compare JSON values strictly, so ``0`` never stands in for ``False``."""
    return value != expected or type(value) is not type(expected)


def _shipped_interaction_contract(
    settings: object, *, source: str, validate: Callable[[object], list[str]]
) -> list[str]:
    """Apply the consumer rules, plus forbid shipping an approval override."""
    failures = [f"{source}: {finding}" for finding in validate(settings)]
    if isinstance(settings, dict):
        configuration = settings.get(_DEFAULT_CHAT_CONFIGURATION)
        if isinstance(configuration, dict) and configuration.keys() - {"mode"}:
            failures.append(
                f"{source}: VS Code '{_DEFAULT_CHAT_CONFIGURATION}' must set only "
                "'mode' in shipped settings, not approvals or other members."
            )
    return failures


def _vscode_contract(settings: object) -> list[str]:
    """Keep workspace tool ownership and native discovery explicit."""
    if not isinstance(settings, dict):
        return ["VS Code settings must be a JSON object."]
    failures = [
        f"VS Code setting '{name}' differs from the project toolchain/discovery contract."
        for name, expected in _VSCODE_TOOLCHAIN.items()
        if _differs(settings.get(name), expected)
    ]
    python = settings.get("[python]")
    if not isinstance(python, dict) or python.get("editor.defaultFormatter") != (
        "charliermarsh.ruff"
    ):
        failures.append("VS Code Python formatting must be owned by Ruff.")
    failures.extend(
        f"VS Code setting '{name}' must keep its documented default."
        for name, default in _VSCODE_DEFAULTS.items()
        if name in settings and _differs(settings[name], default)
    )
    # Defaults to false; a workspace true would run the mirrored Claude hooks
    # alongside ``.github/hooks``.
    if settings.get("chat.useClaudeHooks", False) is not False:
        failures.append("VS Code Local must not execute mirrored Claude hooks.")
    return failures


def _vscode_failures(root: Path) -> list[str]:
    """Validate interaction defaults wherever editor settings are shipped."""
    checker = runpy.run_path(str(_CHAT_CHECKER))
    parse: Callable[[str], object] = checker["parse_settings"]
    validate: Callable[[object], list[str]] = checker["interaction_failures"]
    failures: list[str] = []
    for source in _INTERACTION_SETTINGS_FILES:
        try:
            settings = parse((root / source).read_text(encoding="utf-8"))
        except FileNotFoundError:
            failures.append(f"{source}: VS Code settings file is missing.")
            continue
        except ValueError as exc:
            failures.append(f"{source}: invalid JSON ({exc}).")
            continue
        failures.extend(
            _shipped_interaction_contract(settings, source=source, validate=validate)
        )
        if source == _WORKSPACE_SETTINGS and isinstance(settings, dict):
            failures.extend(_vscode_contract(settings))
    failures.extend(_starter_vscode_failures(root, parse=parse, validate=validate))
    return failures


def _starter_vscode_failures(
    root: Path,
    *,
    parse: Callable[[str], object],
    validate: Callable[[object], list[str]],
) -> list[str]:
    """Check interaction defaults in every rendered editor tooling selection."""
    failures: set[str] = set()
    try:
        source = (root / _STARTER_SETTINGS).read_text(encoding="utf-8")
        template = SandboxedEnvironment(undefined=StrictUndefined).from_string(source)
        for service, web, iac, ci in product(
            ("none", "api"),
            ("none", "react"),
            ("none", "bicep", "terraform"),
            ("github", "azure-devops"),
        ):
            rendered = template.render(service=service, web=web, iac=iac, ci=ci)
            settings = parse(rendered)
            failures.update(
                _shipped_interaction_contract(
                    settings, source=_STARTER_SETTINGS, validate=validate
                )
            )
    except FileNotFoundError:
        failures.add(f"{_STARTER_SETTINGS}: settings file is missing.")
    except (TemplateError, ValueError) as exc:
        failures.add(f"{_STARTER_SETTINGS}: cannot render JSON settings ({exc}).")
    return sorted(failures)


def _copilot_hook_failures(root: Path) -> list[str]:
    """Require the reviewed Copilot session, git, edit-feedback and answer hooks."""
    hooks = root / ".github/hooks"
    # Copilot defaults ``type`` to ``command`` and VS Code Local reads entries
    # without ``type`` as commands, so the entries omit it. Timeouts are explicit
    # and equal to the Claude registrations.
    expected = {
        "answer-guard.json": {
            "preToolUse": [
                {
                    "matcher": _COPILOT_COMPLETION_MATCHER,
                    "bash": _ANSWER_GUARD_BASH,
                    "powershell": _ANSWER_GUARD_POWERSHELL,
                    "timeoutSec": _HOOK_TIMEOUT_SECONDS,
                }
            ]
        },
        "git-guard.json": {
            "preToolUse": [
                {
                    "bash": _GIT_GUARD_BASH,
                    "powershell": _GIT_GUARD_POWERSHELL,
                    "timeoutSec": _HOOK_TIMEOUT_SECONDS,
                    "onFailure": "block",
                }
            ]
        },
        "session-context.json": {
            "sessionStart": [
                {
                    "command": f"{_COMMAND} copilot",
                    "timeoutSec": _HOOK_TIMEOUT_SECONDS,
                }
            ]
        },
        "edit-feedback.json": {
            "postToolUse": [
                {
                    "matcher": _COPILOT_EDIT_MATCHER,
                    "command": f"{_FEEDBACK_COMMAND} copilot",
                    "timeoutSec": _FEEDBACK_TIMEOUT_SECONDS,
                }
            ]
        },
    }
    present = sorted(path.name for path in hooks.glob("*.json"))
    if present != sorted(expected):
        return [f"Copilot hook files {present} differ from the reviewed set."]
    return [
        f".github/hooks/{name}: Copilot hook contract changed without a contract "
        "review."
        for name, events in expected.items()
        if json.loads((hooks / name).read_text(encoding="utf-8"))
        != {"version": 1, "hooks": events}
    ]


def _claude_settings_failures(root: Path) -> list[str]:
    """Require the reviewed Claude hooks and permission defaults."""
    failures: list[str] = []
    settings = json.loads((root / ".claude/settings.json").read_text(encoding="utf-8"))
    if not isinstance(settings, dict):
        return ["Claude settings must be a JSON object."]
    expected_hooks = {
        "SessionStart": [
            {
                "matcher": "startup|resume|clear|compact",
                "hooks": [
                    {
                        "type": "command",
                        "command": f"{_COMMAND} claude",
                        "timeout": _HOOK_TIMEOUT_SECONDS,
                    }
                ],
            }
        ],
        "PreToolUse": [
            {
                "matcher": "*",
                "hooks": [
                    {
                        "type": "command",
                        "command": _CLAUDE_GIT_GUARD_COMMAND,
                        "powershell": _CLAUDE_GIT_GUARD_POWERSHELL,
                        "timeout": _HOOK_TIMEOUT_SECONDS,
                        "onFailure": "block",
                    }
                ],
            }
        ],
        "PostToolUse": [
            {
                "matcher": _CLAUDE_EDIT_MATCHER,
                "hooks": [
                    {
                        "type": "command",
                        "command": f"{_FEEDBACK_COMMAND} claude",
                        "timeout": _FEEDBACK_TIMEOUT_SECONDS,
                    }
                ],
            }
        ],
        "Stop": [
            {
                "hooks": [
                    {
                        "type": "command",
                        "command": f"{_ANSWER_COMMAND} claude",
                        "timeout": _HOOK_TIMEOUT_SECONDS,
                    }
                ],
            }
        ],
    }
    if settings.get("hooks") != expected_hooks:
        failures.append("Claude hook contract changed without a contract review.")
    if settings.get("disableAllHooks", False) is not False:
        failures.append("Claude session hooks must not be disabled (disableAllHooks).")
    if settings.get("permissions") != {
        "defaultMode": "default",
        "deny": [
            "Read(.env)",
            "Read(.env.*)",
            *_PACKAGE_INSTALL_DENY,
            *_VERSION_CONTROL_DENY,
            *_REMOTE_DENY,
        ],
    }:
        failures.append("Claude native permission defaults changed.")
    return failures


def check(root: Path) -> list[str]:
    """Find changed policy scope or hook execution ownership."""
    failures = _copilot_hook_failures(root)
    failures.extend(_claude_settings_failures(root))
    failures.extend(_vscode_failures(root))
    if not (root / "scripts/session_context.py").is_file():
        failures.append("Local session context script is missing.")
    if not (root / "scripts/edit_feedback.py").is_file():
        failures.append("Local edit feedback script is missing.")
    if not (root / "scripts/answer_guard.py").is_file():
        failures.append("Local answer guard script is missing.")
    if not (root / _GIT_GUARD).is_file():
        failures.append("Shared git guard launcher is missing.")
    return failures


def main() -> int:
    """Print native contract failures without changing configuration."""
    try:
        failures = check(_ROOT)
        if not any((_ROOT / name).is_file() for name in _SESSION_PYTHON):
            failures.append(
                "Local Python interpreter is missing. Run task bootstrap to "
                "audit and provision the locked environment; --no-sync hooks never "
                "install dependencies."
            )
    except (OSError, RecursionError, ValueError) as exc:
        sys.stderr.write(f"Native contract cannot be parsed: {exc}\n")
        return 1
    for failure in failures:
        sys.stderr.write(f"{failure}\n")
    if failures:
        return 1
    sys.stdout.write("Repository native adapter contracts passed.\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
