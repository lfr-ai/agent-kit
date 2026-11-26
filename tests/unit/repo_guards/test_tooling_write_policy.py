"""Approval boundaries for development tooling and repository metadata."""

import io
import json
from pathlib import Path
import runpy
import time

import pytest

# Attached arguments, abbreviated options, and look-alike paths are literal fixtures.
# cspell:ignore Afoo githubish Lopytest mpipx opytest refm

_SCRIPTS = Path(__file__).resolve().parents[3] / "packages/shared/.apm/hooks/scripts"
_GUARD = runpy.run_path(str(_SCRIPTS / "tool_guard.py"))
_POLICY = _GUARD["load_policy"](_SCRIPTS / "git-guard.policy")
_LONG_OPTION_COUNT = 21
_LONG_RUN_OPTION_COUNT = 31
_DEPENDENCY_OPTION_LIMIT = 20
_SAFE_OPTION_COUNT = 18
_REVIEW_APM_REPETITIONS = 7200
_REVIEW_DEPENDENCY_REPETITIONS = 925
_REVIEW_NESTED_DEPENDENCY_REPETITIONS = 730
_REVIEW_DIRECTORY_DEPENDENCY_REPETITIONS = 728
_REVIEW_CPU_SECONDS = 5.0
_PATH_INPUT_LIMIT = 65536
_REVIEW_PATH_REPETITIONS = 3000
_OVERSIZED_PATH_REPETITIONS = 11000


@pytest.mark.parametrize(
    "tool",
    [
        "Edit",
        "MultiEdit",
        "Write",
        "NotebookEdit",
        "create",
        "apply_patch",
        "str_replace_editor",
        "str_replace_based_edit_tool",
        "create_file",
        "replace_string_in_file",
        "multi_replace_string_in_file",
        "insert_edit_into_file",
        "edit_notebook_file",
        "edit_file",
        "move_file",
        "rename_file",
        "copy_file",
        "mcp__filesystem__write_file",
        "mcp__filesystem__edit_file",
        "mcp__filesystem__move_file",
        "mcp__filesystem__copy_file",
    ],
)
@pytest.mark.parametrize(
    "path",
    [
        "pytest.ini",
        "nested/pyproject.toml",
        "uv.lock",
        "package.json",
        ".github/workflows/ci.yml",
        ".azuredevops",
        ".azuredevops/pipelines/ci.yml",
        "nested/.azuredevops/pipelines/ci.yaml",
        "packages/delivery/azure-devops/extends/python-ci.yml",
        "azure-devops/templates/release.yml",
        "azure-devops/pipelines/nested/ci.yaml",
        "azure-devops/ci.yml",
        "azure-devops-backup/azure-devops/ci.yml",
        "teams/azure-devops-old/azure-devops/steps/ci.yaml",
        "azure-devops/steps/{% if iac != 'none' %}image.yml{% endif %}.jinja",
        "azure-pipelines.yml",
        "azure-pipelines.yaml",
        "{% if use_ci %}azure-pipelines.yml{% endif %}.jinja",
        ("{% if use_ci %}{% if api %}azure-pipelines.yml{% endif %}{% endif %}.jinja"),
        "ci/azure-pipelines-prod.yaml",
        "ci/azure-pipelines-prod.yml.jinja",
        r"C:\repo\.azuredevops\pipelines\ci.yml",
        r"C:\repo\AZURE-PIPELINES.YAML",
        "packages/starter/template/.azuredevops/pipelines/ci.yml.jinja",
        (
            "packages/starter/template/.azuredevops/pipelines/"
            "{% if iac != 'none' %}image.yml{% endif %}.jinja"
        ),
        (
            "packages/starter/template/{% if service == 'api' %}"
            ".github{% endif %}/workflows/ci.yml.jinja"
        ),
        (
            "templates/{% if use_github %}.github"
            "{% else %}disabled{% endif %}/workflows/ci.yml.jinja"
        ),
        (
            "templates/{% if use_github %}.github-backup"
            "{% else %}.github{% endif %}/workflows/ci.yml.jinja"
        ),
        ("templates/{% if count % 2 == 0 %}.github{% endif %}/workflows/ci.yml.jinja"),
        ".vscode/settings.json",
        "packages/example/.apm/instructions/service.md",
        ".pre-commit-config.yaml",
        ".cspell/project-terms.txt",
        ".apm-local/installation",
        "apm.lock.yaml",
        "AGENTS.md",
        "PROJECT.md",
        "CODE_OF_CONDUCT.md",
        "SUPPORT.md",
        "scripts/verify.py",
        "scripts/session_context.py",
        ".cz.toml",
        "nested/uv.toml",
        "tests/conftest.py",
        "app/vite.config.ts",
        "project.code-workspace",
        "infra/.terraform.lock.hcl",
        "nested/poetry.lock",
        "nested/Pipfile.lock",
    ],
)
def test_tooling_file_edits_require_approval(tool: str, path: str) -> None:
    call = _GUARD["ToolCall"](tool_name=tool, commands=(), paths=(path,))

    decision = _GUARD["evaluate"](_POLICY, call, {})

    assert decision.decision == "ask"
    assert decision.reason is not None
    assert "explicit" in decision.reason


@pytest.mark.parametrize(
    "tool",
    [
        "create_directory",
        "mcp__filesystem__create_directory",
        "move_file",
        "rename_file",
        "copy_file",
        "mcp__filesystem__move_file",
        "mcp__filesystem__copy_file",
    ],
)
@pytest.mark.parametrize(
    "path",
    [
        "azure-devops",
        "packages/delivery/azure-devops/extends",
        "azure-devops/pipelines/nested",
        "azure-devops/pipelines.v2",
        "azure-devops-backup/azure-devops/pipelines",
    ],
)
def test_pipeline_directory_operations_require_approval(tool: str, path: str) -> None:
    call = _GUARD["ToolCall"](tool_name=tool, commands=(), paths=(path,))

    assert _GUARD["evaluate"](_POLICY, call, {}).decision == "ask"


@pytest.mark.parametrize(
    ("payload", "nested"),
    [
        (
            {"tool_name": "Edit", "tool_input": {"file_path": "pytest.ini"}},
            True,
        ),
        (
            {
                "tool_name": "Edit",
                "tool_input": {"file_path": ".azuredevops/pipelines/ci.yml"},
            },
            True,
        ),
        (
            {
                "tool_name": "Edit",
                "tool_input": {
                    "uri": "file:///C:/repo/azure-devops/pipelines/ci.yml",
                },
                "cwd": "C:/repo",
            },
            True,
        ),
        (
            {
                "tool_name": "PowerShell",
                "tool_input": {
                    "command": (
                        "New-Item -ItemType File -Path azure-devops/steps -Name ci.yml"
                    ),
                },
            },
            True,
        ),
        (
            {
                "toolName": "apply_patch",
                "toolArgs": json.dumps(
                    {
                        "input": (
                            "*** Begin Patch\n"
                            "*** Update File: azure-pipelines.yaml\n"
                            "@@\n-old\n+new\n"
                            "*** End Patch\n"
                        )
                    }
                ),
            },
            False,
        ),
        (
            {
                "toolName": "apply_patch",
                "toolArgs": json.dumps(
                    {
                        "input": (
                            "*** Begin Patch\n"
                            "*** Update File: pyproject.toml\n"
                            "@@\n-old\n+new\n"
                            "*** End Patch\n"
                        )
                    }
                ),
            },
            False,
        ),
        (
            {
                "tool_name": "multi_replace_string_in_file",
                "tool_input": {
                    "replacements": [
                        {"filePath": "src/app.py"},
                        {"filePath": ".vscode/settings.json"},
                    ]
                },
            },
            True,
        ),
        (
            {
                "tool_name": "apply_patch",
                "tool_input": {
                    "input": (
                        "*** Begin Patch\n"
                        "*** Update File: src/app.py\n"
                        "*** Move to: nested/pyproject.toml\n"
                        "@@\n-old\n+new\n"
                        "*** End Patch\n"
                    )
                },
            },
            True,
        ),
        (
            {
                "toolName": "mcp__filesystem__move_file",
                "toolArgs": {
                    "source": "src/old.py",
                    "destination": "file:///C:/repo/.vscode/settings.json",
                },
            },
            False,
        ),
    ],
)
def test_tooling_approval_uses_the_host_hook_protocol(
    payload: dict[str, object], nested: bool
) -> None:
    stdout = io.StringIO()
    stderr = io.StringIO()

    status = _GUARD["run_hook"](
        policy_path=_SCRIPTS / "git-guard.policy",
        runtime="auto",
        fail_mode="closed",
        audit_log=None,
        stdin=io.BytesIO(json.dumps(payload).encode()),
        stdout=stdout,
        stderr=stderr,
    )

    output = json.loads(stdout.getvalue())
    body = output["hookSpecificOutput"] if nested else output
    assert status == 0
    assert body["permissionDecision"] == "ask"
    assert stderr.getvalue() == ""


@pytest.mark.parametrize(
    ("runtime", "nested"),
    [("claude", True), ("vscode", True), ("copilot-cli", False)],
)
def test_explicit_runtime_selects_output_for_ambiguous_pascal_case_payloads(
    runtime: str, nested: bool
) -> None:
    payload = {
        "hook_event_name": "PreToolUse",
        "tool_name": "Edit",
        "tool_input": {
            "input": (
                "*** Begin Patch\n"
                "*** Update File: pytest.ini\n"
                "@@\n-old\n+new\n"
                "*** End Patch\n"
            )
        },
    }
    stdout = io.StringIO()
    stderr = io.StringIO()

    status = _GUARD["run_hook"](
        policy_path=_SCRIPTS / "git-guard.policy",
        runtime=runtime,
        fail_mode="closed",
        audit_log=None,
        stdin=io.BytesIO(json.dumps(payload).encode()),
        stdout=stdout,
        stderr=stderr,
    )

    output = json.loads(stdout.getvalue())
    body = output["hookSpecificOutput"] if nested else output
    assert status == 0
    assert body["permissionDecision"] == "ask"
    assert stderr.getvalue() == ""


@pytest.mark.parametrize(
    ("tool", "command", "path"),
    [
        ("Read", "", "pytest.ini"),
        ("view", "", ".github/workflows/ci.yml"),
        ("view", "", ".azuredevops/pipelines/ci.yml"),
        ("view", "", "azure-pipelines.yaml"),
        ("edit", "", "src/app.py"),
        ("edit", "", "docs/azure-pipelines-overview.md"),
        ("edit", "", "azure-pipelines.yaml.example"),
        ("edit", "", "src/azure-devops-client.py"),
        ("edit", "", "src/azure-devops-backup/ci.yaml"),
        ("edit", "", "azure-devops/src/app.py"),
        ("edit", "", "azure-devops/src/worker"),
        ("Write", "", "azure-devops/src/worker"),
        ("apply_patch", "", "azure-devops/src/worker"),
        ("edit", "", "packages/team/azure-devops/src/app.py"),
        ("edit", "", "src/{% if enabled %}api{% endif %}/main.py"),
        ("edit", "", "src/{% if enabled %}.githubish{% endif %}/main.py"),
        ("edit", "", "src/{% if enabled %}.github-backup{% endif %}/main.py"),
        ("edit", "", "src/{% if enabled %}.github{% endif %}-client/main.py.jinja"),
        (
            "edit",
            "",
            (
                "src/{% if enabled %}.github{% endif %}-client"
                "{% if feature %}{% endif %}/main.py.jinja"
            ),
        ),
        ("unknown_editor", "", "pytest.ini"),
        ("bash", "cat pyproject.toml", ""),
        ("bash", "cat azure-pipelines.yaml", ""),
        ("powershell", "Get-Content pytest.ini", ""),
    ],
)
def test_reads_source_edits_and_unknown_tools_remain_with_native_permissions(
    tool: str, command: str, path: str
) -> None:
    call = _GUARD["ToolCall"](
        tool_name=tool,
        commands=(command,) if command else (),
        paths=(path,) if path else (),
    )

    decision = _GUARD["evaluate"](_POLICY, call, {})

    assert decision.decision == "allow"
    assert _GUARD["render"](decision, "claude") is None


@pytest.mark.parametrize(
    ("tool", "command", "path"),
    [
        ("Edit", "", "src/app.py"),
        ("Edit", "", "settings.yaml"),
        ("Edit", "", "jobs/worker.yaml"),
        ("Edit", "", "resources/messages.yaml"),
        ("Edit", "", "templates/index.html"),
        ("Edit", "", "jobs/worker.py"),
        ("Edit", "", r"C:\work\azure-devops\settings.yaml"),
        ("Edit", "", r"C:\work\azure-devops\jobs\worker.yaml"),
        ("Bash", "printf changed > src/app.py", ""),
    ],
)
def test_azure_devops_workspace_name_does_not_protect_source_files(
    tool: str, command: str, path: str
) -> None:
    call = _GUARD["ToolCall"](
        tool_name=tool,
        commands=(command,) if command else (),
        paths=(path,) if path else (),
        cwd=r"C:\work\azure-devops",
    )

    decision = _GUARD["evaluate"](_POLICY, call, {})

    assert decision.decision == "allow"
    assert _GUARD["render"](decision, "claude") is None


@pytest.mark.parametrize(
    "path",
    [
        "azure-devops/steps/ci.yml",
        r"C:\work\project\azure-devops\steps\ci.yml",
        r"c:\WORK\project\azure-devops\steps\ci.yml",
    ],
)
def test_azure_devops_config_paths_inside_cwd_require_approval(path: str) -> None:
    call = _GUARD["ToolCall"](
        tool_name="Edit", commands=(), paths=(path,), cwd=r"C:\work\project"
    )

    assert _GUARD["evaluate"](_POLICY, call, {}).decision == "ask"


@pytest.mark.parametrize(
    ("cwd", "uri"),
    [
        (
            r"C:\work\project",
            "file:///C:/work/project/azure-devops/steps/ci.yml",
        ),
        (
            r"C:\work\my project",
            "file:///C%3A/work/my%20project/azure-devops/steps/ci.yml",
        ),
        (
            r"C:\work\project",
            "file://localhost/C:/work/project/azure-devops/%73teps/ci.yml",
        ),
        (
            r"C:\work\project",
            "file://%6Cocalhost/C:/work/project/azure-devops/steps/ci.yml",
        ),
        (
            r"C:\work\project",
            "file:///C:/work/project/azure-devops%5Csteps%5Cci.yml",
        ),
        (
            r"C:\work\project",
            "file://C%3A/work/project/azure-devops/steps/ci.yml",
        ),
        (
            r"C:\work\project",
            (
                "file:///C:/work/project/templates/%7B%25%20if%20enabled%20%25%7D"
                ".github%7B%25%20endif%20%25%7D/workflows/ci.yml.jinja"
            ),
        ),
    ],
)
def test_file_uris_match_protected_paths(cwd: str, uri: str) -> None:
    call = _GUARD["ToolCall"](tool_name="Edit", commands=(), paths=(uri,), cwd=cwd)

    assert _GUARD["evaluate"](_POLICY, call, {}).decision == "ask"


@pytest.mark.parametrize(
    "uri",
    [
        "file:///C:/repo/%2egithub/hooks/config.json",
        "file:///C:/repo/%2egithub%5Chooks%5Cconfig.json",
        "file://%73erver/share/repo/%2egithub%5chooks%5cconfig.json",
    ],
)
def test_encoded_uri_cannot_bypass_hook_denial(uri: str) -> None:
    call = _GUARD["ToolCall"](
        tool_name="Edit",
        commands=(),
        paths=(uri,),
    )

    assert _GUARD["evaluate"](_POLICY, call, {}).decision == "deny"


@pytest.mark.parametrize(
    "payload",
    [
        {
            "tool_name": "Edit",
            "tool_input": {"uri": "file:///C:/repo/%2egithub%5Chooks%5Cconfig.json"},
        },
        {
            "tool_name": "PowerShell",
            "tool_input": {
                "command": (
                    "New-Item -ItemType File -Path .github/copilot -Name settings.json"
                ),
            },
        },
    ],
)
@pytest.mark.parametrize("runtime", ["claude", "copilot-cli", "vscode"])
def test_guard_denial_uses_the_host_hook_protocol(
    runtime: str, payload: dict[str, object]
) -> None:
    stdout = io.StringIO()
    stderr = io.StringIO()

    status = _GUARD["run_hook"](
        policy_path=_SCRIPTS / "git-guard.policy",
        runtime=runtime,
        fail_mode="closed",
        audit_log=None,
        stdin=io.BytesIO(json.dumps(payload).encode()),
        stdout=stdout,
        stderr=stderr,
    )

    output = json.loads(stdout.getvalue())
    body = output if runtime == "copilot-cli" else output["hookSpecificOutput"]
    assert status == 0
    assert body["permissionDecision"] == "deny"
    assert stderr.getvalue() == ""


@pytest.mark.parametrize(
    ("uri", "expected"),
    [
        ("file://server/share/repo/ci.yml", "/server/share/repo/ci.yml"),
        ("file://C:/repo/ci.yml", "c:/repo/ci.yml"),
        ("file:///C:/repo/one%5Ctwo", "c:/repo/one/two"),
        ("file:///home/repo/ci.yml", "/home/repo/ci.yml"),
    ],
)
def test_file_uri_normalization_retains_its_root(uri: str, expected: str) -> None:
    assert _GUARD["normalize_path"](uri) == expected


def test_invalid_file_uri_follows_hook_failure_mode() -> None:
    payload = {
        "tool_name": "Edit",
        "tool_input": {"uri": "file:///C:/repo/%FF"},
    }
    stdout = io.StringIO()
    stderr = io.StringIO()

    status = _GUARD["run_hook"](
        policy_path=_SCRIPTS / "git-guard.policy",
        runtime="claude",
        fail_mode="closed",
        audit_log=None,
        stdin=io.BytesIO(json.dumps(payload).encode()),
        stdout=stdout,
        stderr=stderr,
    )

    assert status == 2
    assert stdout.getvalue() == ""
    assert "utf-8" in stderr.getvalue()
    assert payload["tool_input"]["uri"] not in stderr.getvalue()


def test_percent_escapes_in_non_uri_paths_remain_literal() -> None:
    call = _GUARD["ToolCall"](
        tool_name="Edit", commands=(), paths=("src/%2eazuredevops/ci.yml",)
    )

    assert _GUARD["evaluate"](_POLICY, call, {}).decision == "allow"


@pytest.mark.parametrize(
    ("tool", "command", "path"),
    [
        ("Edit", "", "steps/build.yml"),
        ("Bash", "mv pipelines/nested archive", ""),
    ],
)
@pytest.mark.parametrize("marker", ["directory", "file"])
def test_azure_devops_paths_from_within_git_checkout_require_approval(
    tmp_path: Path, tool: str, command: str, path: str, marker: str
) -> None:
    if marker == "directory":
        (tmp_path / ".git").mkdir()
    else:
        (tmp_path / ".git").write_text("gitdir: ../worktree\n", encoding="utf-8")
    cwd = tmp_path / "infra" / "azure-devops"
    cwd.mkdir(parents=True)
    call = _GUARD["ToolCall"](
        tool_name=tool,
        commands=(command,) if command else (),
        paths=(path,) if path else (),
        cwd=str(cwd),
    )

    assert _GUARD["evaluate"](_POLICY, call, {}).decision == "ask"


@pytest.mark.parametrize("path", ["settings.yaml", "jobs/worker.yaml", "src/app.py"])
def test_git_checkout_named_azure_devops_preserves_source_edits(
    tmp_path: Path, path: str
) -> None:
    cwd = tmp_path / "azure-devops"
    cwd.mkdir()
    (cwd / ".git").mkdir()
    call = _GUARD["ToolCall"](
        tool_name="Edit", commands=(), paths=(str(cwd / path),), cwd=str(cwd)
    )

    assert _GUARD["evaluate"](_POLICY, call, {}).decision == "allow"


def test_git_checkout_discovery_has_a_bounded_search(tmp_path: Path) -> None:
    (tmp_path / ".git").mkdir()
    cwd = tmp_path
    for _ in range(_GUARD["_MAX_REPOSITORY_ANCESTORS"] - 1):
        cwd /= "d"
        cwd.mkdir()

    assert _GUARD["_checkout_root"](str(cwd)) == _GUARD["normalize_path"](str(tmp_path))

    cwd /= "d"
    cwd.mkdir()
    assert _GUARD["_checkout_root"](str(cwd)) is None


@pytest.mark.parametrize(("fail_mode", "expected_status"), [("closed", 2), ("open", 0)])
def test_git_checkout_discovery_failure_follows_policy(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    fail_mode: str,
    expected_status: int,
) -> None:
    policy = json.loads((_SCRIPTS / "git-guard.policy").read_text(encoding="utf-8"))
    policy["fail_mode"] = fail_mode
    policy_path = tmp_path / "policy.json"
    policy_path.write_text(json.dumps(policy), encoding="utf-8")
    payload = {
        "tool_name": "Edit",
        "tool_input": {"file_path": "src/app.py"},
        "cwd": str(tmp_path),
    }

    def broken_marker(_directory: Path) -> bool:
        message = "Git marker access denied"
        raise PermissionError(message)

    monkeypatch.setitem(
        _GUARD["evaluate"].__globals__, "_has_git_marker", broken_marker
    )
    stdout = io.StringIO()
    stderr = io.StringIO()
    status = _GUARD["run_hook"](
        policy_path=policy_path,
        runtime="claude",
        fail_mode="closed",
        audit_log=None,
        stdin=io.BytesIO(json.dumps(payload).encode()),
        stdout=stdout,
        stderr=stderr,
    )

    assert status == expected_status
    assert stdout.getvalue() == ""
    assert "Git marker access denied" in stderr.getvalue()


def test_interpreter_indirection_is_not_mistaken_for_enforced_containment() -> None:
    call = _GUARD["ToolCall"](
        tool_name="Bash",
        commands=("python -c \"open('pytest.ini', 'w').write('changed')\"",),
        paths=(),
    )

    decision = _GUARD["evaluate"](_POLICY, call, {})

    assert decision.decision == "allow"
    assert _GUARD["render"](decision, "copilot-cli") is None


@pytest.mark.parametrize(
    ("operation", "expected"),
    [("view", None), ("str_replace", "ask")],
)
@pytest.mark.parametrize(
    "editor", ["str_replace_editor", "str_replace_based_edit_tool"]
)
def test_editor_view_does_not_count_as_a_write(
    editor: str, operation: str, expected: str | None
) -> None:
    payload = {
        "tool_name": editor,
        "tool_input": {"command": operation, "path": "pyproject.toml"},
    }
    stdout = io.StringIO()
    stderr = io.StringIO()

    status = _GUARD["run_hook"](
        policy_path=_SCRIPTS / "git-guard.policy",
        runtime="claude",
        fail_mode="closed",
        audit_log=None,
        stdin=io.BytesIO(json.dumps(payload).encode()),
        stdout=stdout,
        stderr=stderr,
    )

    assert status == 0
    assert stderr.getvalue() == ""
    if expected is None:
        assert stdout.getvalue() == ""
    else:
        assert (
            json.loads(stdout.getvalue())["hookSpecificOutput"]["permissionDecision"]
            == expected
        )


@pytest.mark.parametrize(
    ("tool", "command", "expected"),
    [
        ("Bash", 'printf x > "work (copy)/.github/hooks/config.json"', "deny"),
        ("Bash", 'printf x > "work (copy)/pyproject.toml"', "ask"),
        ("Bash", "echo changed &> pytest.ini", "ask"),
        ("Bash", "echo changed &>> .github/hooks/config.json", "deny"),
        ("Bash", "echo changed >| pytest.ini", "ask"),
        ("Bash", "echo changed >& pytest.ini", "ask"),
        ("Bash", "echo safe;>pytest.ini", "ask"),
        ("Bash", "exec 3<>pytest.ini", "ask"),
        ("PowerShell", 'Set-Content "work (copy)/pyproject.toml" x', "ask"),
        ("Bash", "sed -E -i s/a/b/ .github/hooks/config.json", "deny"),
        ("Bash", "sed -E -i s/a/b/ pytest.ini", "ask"),
        ("Bash", "/usr/bin/sed -i s/a/b/ pytest.ini", "ask"),
        ("Bash", "curl -opytest.ini https://example.test/config", "ask"),
        ("Bash", "wget -Opytest.ini https://example.test/config", "ask"),
        ("Bash", "curl -I https://example.test/pytest.ini", "allow"),
        ("Bash", "sed -n '1,10p' pytest.ini", "allow"),
        ("Bash", "rg 'mv .github/hooks' docs", "allow"),
        ("Bash", "rg 'printf x > .github/hooks/config.json' docs", "allow"),
        ("Bash", "apm update -gy", "deny"),
        ("Bash", "apm update -yg", "deny"),
        ("Bash", "apm update user/repo#tag --global", "deny"),
        ("Bash", 'apm update "#tag" --global', "deny"),
        ("Bash", "apm update --global --yes # not --dry-run", "deny"),
        ("Bash", "echo safe # comment\napm update --global", "deny"),
        ("Bash", "apm update --global # comment\necho --dry-run", "deny"),
        ("Bash", "apm update --global -- --dry-run", "deny"),
        ("Bash", 'apm update --global "note --dry-run extra"', "deny"),
        ("Bash", "apm update --global --dry-run", "allow"),
        ("Bash", "uv remove requests --group dev--no-sync", "deny"),
        ("Bash", 'uv remove requests --group "dev --no-sync extra"', "deny"),
        ("Bash", "uv lock --upgrade # not --check", "ask"),
        ("Bash", "uv run python --no-sync", "deny"),
        ("Bash", "uv run --locked --no-sync pytest", "allow"),
        ("Bash", "printf '%s' '>' pytest.ini", "allow"),
        ("Bash", "printf '%s' '&>' pytest.ini", "allow"),
        ("Bash", "printf '%s' ';' sed -i s/a/b/ pytest.ini", "allow"),
        ("Bash", r"printf '%s' \> pytest.ini", "allow"),
        ("Bash", "echo safe\nsed -i s/a/b/ pytest.ini", "ask"),
        ("Bash", "sed -i s/a/b/ pytest.\\\nini", "ask"),
        ("PowerShell", "Write-Output safe\nSet-Content pytest.ini x", "ask"),
        ("PowerShell", "Write-Output '>' pytest.ini", "allow"),
        ("PowerShell", "Write-Output `> pytest.ini", "allow"),
        ("cmd", "echo ^> pytest.ini", "allow"),
        ("cmd", "echo safe\ncopy input.txt pytest.ini", "ask"),
        ("PowerShell", r"Set-Content 'C:\work (copy)\pytest.ini' x", "ask"),
        ("PowerShell", "Set-Content -Path:pytest.ini -Value:x", "ask"),
        (
            "PowerShell",
            r"& 'C:\Program Files\Tools\bin\sed.exe' -i s/a/b/ pytest.ini",
            "ask",
        ),
        ("PowerShell", "apm update <# not --dry-run #> --global", "deny"),
        ("PowerShell", "apm update <#\n--dry-run\n#> --global", "deny"),
        ("PowerShell", "apm update --global <# not --dry-run #>", "deny"),
        ("PowerShell", "Set-Content <# comment #> pytest.ini x", "ask"),
        ("PowerShell", "Write-Output '<# > pytest.ini #>'", "allow"),
        ("PowerShell", "if ($true) { Set-Content pytest.ini x }", "ask"),
        ("PowerShell", "Write-Output @'\ndon't touch > pytest.ini\n'@", "allow"),
        (
            "PowerShell",
            "@'\ndon't touch\n'@ | Set-Content pytest.ini",
            "ask",
        ),
        ("PowerShell", "Set-Content @'\npytest.ini\n'@ x", "ask"),
        ("PowerShell", 'Set-Content @"\npytest.ini\n"@ x', "ask"),
    ],
)
def test_literal_shell_boundaries_respect_quotes_and_option_tokens(
    tool: str, command: str, expected: str
) -> None:
    call = _GUARD["ToolCall"](tool_name=tool, commands=(command,), paths=())

    assert _GUARD["evaluate"](_POLICY, call, {}).decision == expected


@pytest.mark.parametrize(("fail_mode", "expected"), [("closed", 2), ("open", 0)])
@pytest.mark.parametrize(
    ("tool", "command"),
    [
        ("Bash", "echo 'unfinished"),
        ("Bash", "echo \x00unfinished"),
        ("PowerShell", "Write-Output @'\nunfinished"),
        ("PowerShell", "Write-Output <# unfinished"),
    ],
)
def test_unparseable_shell_syntax_reports_policy_failure(
    tmp_path: Path, fail_mode: str, expected: int, tool: str, command: str
) -> None:
    policy = json.loads((_SCRIPTS / "git-guard.policy").read_text(encoding="utf-8"))
    policy["fail_mode"] = fail_mode
    path = tmp_path / "policy.json"
    path.write_text(json.dumps(policy), encoding="utf-8")
    payload = {"tool_name": tool, "tool_input": {"command": command}}
    stdout = io.StringIO()
    stderr = io.StringIO()

    status = _GUARD["run_hook"](
        policy_path=path,
        runtime="claude",
        fail_mode="closed",
        audit_log=None,
        stdin=io.BytesIO(json.dumps(payload).encode()),
        stdout=stdout,
        stderr=stderr,
    )

    assert status == expected
    assert stdout.getvalue() == ""
    assert "cannot safely inspect shell syntax" in stderr.getvalue()
    assert "unfinished" not in stderr.getvalue()


@pytest.mark.parametrize(
    ("commands", "expected_status"),
    [
        (("echo " + "x" * (65536 - 5),), 0),
        (("echo " + "x" * (65536 - 4),), 2),
        (("x" * 32768, "x" * 32769), 2),
        (("echo " + "\ufdfa" * 4000,), 2),
    ],
)
def test_shell_processing_has_a_normalized_cumulative_size_limit(
    commands: tuple[str, ...], expected_status: int
) -> None:
    payload = {"tool_name": "Bash", "tool_input": {"command": commands}}
    stdout = io.StringIO()
    stderr = io.StringIO()

    status = _GUARD["run_hook"](
        policy_path=_SCRIPTS / "git-guard.policy",
        runtime="claude",
        fail_mode="closed",
        audit_log=None,
        stdin=io.BytesIO(json.dumps(payload).encode()),
        stdout=stdout,
        stderr=stderr,
    )

    assert status == expected_status
    assert stdout.getvalue() == ""
    if expected_status:
        assert "shell commands exceed 65536 characters" in stderr.getvalue()
    else:
        assert stderr.getvalue() == ""


@pytest.mark.parametrize(
    ("tool", "prefix", "suffix"),
    [
        ("Bash", "printf %s ", ""),
        ("PowerShell", "Write-Output '", "'"),
    ],
)
@pytest.mark.parametrize(
    ("size", "expected_status"),
    [(_PATH_INPUT_LIMIT, 0), (_PATH_INPUT_LIMIT + 1, 2)],
)
def test_internal_comma_markers_do_not_reduce_the_shell_size_limit(
    tool: str, prefix: str, suffix: str, size: int, expected_status: int
) -> None:
    command = prefix + "," * (size - len(prefix) - len(suffix)) + suffix
    payload = {"tool_name": tool, "tool_input": {"command": command}}
    stdout = io.StringIO()
    stderr = io.StringIO()

    status = _GUARD["run_hook"](
        policy_path=_SCRIPTS / "git-guard.policy",
        runtime="claude",
        fail_mode="closed",
        audit_log=None,
        stdin=io.BytesIO(json.dumps(payload).encode()),
        stdout=stdout,
        stderr=stderr,
    )

    assert status == expected_status
    assert stdout.getvalue() == ""
    if expected_status:
        assert "shell commands exceed 65536 characters" in stderr.getvalue()
        assert command not in stderr.getvalue()
    else:
        assert stderr.getvalue() == ""


def test_powershell_combined_paths_share_the_shell_size_limit() -> None:
    command = (
        "New-Item -Path a,b,c,d -Name "
        + "x" * (_PATH_INPUT_LIMIT // 4)
        + " -ItemType File"
    )
    payload = {"tool_name": "PowerShell", "tool_input": {"command": command}}
    stdout = io.StringIO()
    stderr = io.StringIO()

    status = _GUARD["run_hook"](
        policy_path=_SCRIPTS / "git-guard.policy",
        runtime="claude",
        fail_mode="closed",
        audit_log=None,
        stdin=io.BytesIO(json.dumps(payload).encode()),
        stdout=stdout,
        stderr=stderr,
    )

    assert status == 2
    assert stdout.getvalue() == ""
    assert "shell commands exceed 65536 characters" in stderr.getvalue()
    assert command not in stderr.getvalue()


@pytest.mark.parametrize(
    ("tool", "command"),
    [
        ("Bash", "printf 'changed' > pytest.ini"),
        ("Bash", "echo changed >> nested/pyproject.toml"),
        ("Bash", "cp template.yml .github/workflows/ci.yml"),
        ("Bash", "printf changed > .azuredevops/pipelines/ci.yml"),
        ("Bash", "mkdir .azuredevops"),
        ("Bash", "mkdir -p azure-devops/pipelines/nested"),
        ("Bash", "mkdir -p azure-devops/pipelines.v2"),
        ("Bash", "mv azure-devops/pipelines/nested archive"),
        ("Bash", "mv azure-devops/pipelines.v2 archive"),
        ("Bash", "cp azure-devops/src/app.py archive"),
        ("Bash", "cp template.yml azure-devops-backup/azure-devops/ci.yml"),
        (
            "Bash",
            "wget --directory-prefix=azure-devops/pipelines.v2 https://example.test/x",
        ),
        (
            "Bash",
            "curl --create-dirs -o azure-devops/pipelines.v2/x.py https://example.test",
        ),
        ("PowerShell", "Move-Item azure-devops/pipelines/nested archive"),
        (
            "Bash",
            "cp template.yml packages/delivery/azure-devops/extends/python-ci.yml",
        ),
        (
            "Bash",
            (
                'printf changed > "packages/starter/template/'
                "{% if service == 'api' %}.github{% endif %}/workflows/ci.yml.jinja\""
            ),
        ),
        ("Bash", "mv package.json package.json.old"),
        ("Bash", "touch uv.lock"),
        ("Bash", "rm uv.lock"),
        ("Bash", "sed -i 's/a/b/' pytest.ini"),
        ("Bash", "printf changed | tee .vscode/settings.json"),
        ("Bash", "curl https://example.test/config -o pytest.ini"),
        ("Bash", 'printf changed > "nested/my project/pytest.ini"'),
        ("Bash", "mkdir .github/workflows"),
        ("Bash", "mkdir unrelated > scratch.txt azure-devops/pipelines.v2"),
        ("Bash", "mkdir unrelated > azure-devops/pipelines/ci.yml"),
        ("Bash", "cp /dev/stdin azure-devops/ci.yml <<< input"),
        ("PowerShell", "Set-Content -Path pytest.ini -Value changed"),
        ("PowerShell", "Set-Content -Path azure-pipelines.yaml -Value changed"),
        ("PowerShell", "Copy-Item template.yml .github/workflows/ci.yml"),
        ("PowerShell", "Move-Item package.json package.json.old"),
        ("PowerShell", "New-Item .vscode/settings.json"),
        ("PowerShell", "New-Item -ItemType Directory -Path azure-devops/pipelines.v2"),
        ("PowerShell", "New-Item -ItemType File -Path azure-devops/pipelines/ci.yml"),
        (
            "PowerShell",
            "New-Item -ItemType File -Path azure-devops/steps -Name ci.yml",
        ),
        ("PowerShell", "ni azure-devops/steps -Name ci.yml -ItemType File"),
        ("PowerShell", "New-Item -It File -Pa azure-devops/steps -Na ci.yml"),
        (
            "PowerShell",
            "New-Item -Name ci.yml -Path:azure-devops/steps -ItemType File",
        ),
        (
            "PowerShell",
            "New-Item -ItemType File -Force -Path azure-devops/pipelines/new/file.py",
        ),
        (
            "PowerShell",
            "New-Item -It File -Fo -Pa azure-devops/pipelines/new/file.py",
        ),
        (
            "PowerShell",
            "New-Item -ItemType File -Force:$false -Path azure-devops/src/worker.py",
        ),
        (
            "PowerShell",
            "New-Item -Value '-ItemType' File -Path azure-devops/pipelines.v2",
        ),
        ("PowerShell", "Write-Output changed | Out-File pytest.ini"),
        ("PowerShell", "ni .vscode/settings.json"),
    ],
)
def test_literal_shell_writes_require_approval(tool: str, command: str) -> None:
    call = _GUARD["ToolCall"](tool_name=tool, commands=(command,), paths=())

    assert _GUARD["evaluate"](_POLICY, call, {}).decision == "ask"


@pytest.mark.parametrize(
    ("tool", "command"),
    [
        ("Bash", "cat pyproject.toml"),
        ("Bash", "sed -n '1,10p' pytest.ini"),
        ("Bash", "cat pytest.ini | tee output.txt"),
        ("Bash", "cat pytest.ini > output.txt"),
        ("Bash", "cat .azuredevops/pipelines/ci.yml"),
        ("Bash", "cat azure-pipelines.yaml > output.txt"),
        ("Bash", "echo changed > src/app.py"),
        ("Bash", "printf changed > azure-devops/src/worker"),
        ("Bash", "touch azure-devops/src/worker"),
        ("Bash", "wget -O azure-devops/src/app.py https://example.test/app.py"),
        ("Bash", "curl -o azure-devops/src/app.py https://example.test/app.py"),
        ("Bash", "mkdir unrelated > azure-devops/src/worker.py"),
        ("Bash", "mkdir unrelated 2> azure-devops/src/worker.py"),
        ("Bash", "mkdir unrelated < azure-devops/src/worker.py"),
        ("Bash", "cp /dev/stdin scratch.txt <<< azure-devops/src/worker.py"),
        ("Bash", "cp /dev/stdin scratch.txt <<< .github/hooks/config.json"),
        ("Bash", "cp /dev/stdin scratch.txt < .github/hooks/config.json"),
        ("Bash", "touch 'src,.github/hooks/tool-guard.json'"),
        ("Bash", "touch src,.github/hooks/tool-guard.json"),
        ("Bash", "touch src,azure-devops/steps/ci.yml"),
        ("Bash", "echo changed > docs/azure-pipelines-overview.md"),
        ("PowerShell", "Get-Content pytest.ini"),
        ("PowerShell", "Get-Content azure-pipelines.yml"),
        ("PowerShell", "Set-Content src/app.py changed"),
        ("PowerShell", "New-Item -ItemType File -Path azure-devops/src/worker"),
        ("PowerShell", "New-Item -Type:File -Path azure-devops/src/worker.py"),
        ("PowerShell", "ni -Path azure-devops/src/worker -ItemType FILE"),
        (
            "PowerShell",
            "New-Item -Path azure-devops/src -Name worker.py -ItemType File",
        ),
        (
            "PowerShell",
            "New-Item -ItemType File -Path 'src,.github/copilot' -Name settings.json",
        ),
        (
            "PowerShell",
            "New-Item -ItemType File -Path src`,.github/copilot -Name settings.json",
        ),
    ],
)
def test_shell_reads_and_source_writes_stay_in_normal_permission_flow(
    tool: str, command: str
) -> None:
    call = _GUARD["ToolCall"](tool_name=tool, commands=(command,), paths=())

    decision = _GUARD["evaluate"](_POLICY, call, {})

    assert decision.decision == "allow"
    assert _GUARD["render"](decision, "copilot-cli") is None


@pytest.mark.parametrize(
    "command",
    [
        "uv add --no-sync example",
        "uv remove --no-sync example",
        "uv init",
        "uv lock",
        "uv lock --upgrade",
        "pre-commit autoupdate",
        "npm init",
        "npm pkg set scripts.test=pytest",
        "apm install --no-scripts",
        "apm update",
        "apm lock",
        "apm compile",
        "cargo update",
        "go mod tidy",
        "npm version patch",
        "terraform providers lock",
        "tofu providers lock",
    ],
)
def test_known_metadata_generators_require_approval(command: str) -> None:
    call = _GUARD["ToolCall"](tool_name="Bash", commands=(command,), paths=())

    assert _GUARD["evaluate"](_POLICY, call, {}).decision == "ask"


@pytest.mark.parametrize(
    "command",
    [
        "uv lock --check",
        "uv tree --locked",
        "uv run --locked --no-sync pytest",
        "pre-commit --version",
        "npm pkg get scripts",
        "apm update --dry-run",
        "apm install --dry-run",
    ],
)
def test_read_only_generator_neighbors_do_not_request_approval(command: str) -> None:
    call = _GUARD["ToolCall"](tool_name="Bash", commands=(command,), paths=())

    assert _GUARD["evaluate"](_POLICY, call, {}).decision == "allow"


@pytest.mark.parametrize(
    ("tool", "commands", "paths"),
    [
        ("Edit", (), (".github/hooks/tool-guard.json",)),
        ("Edit", (), (".azuredevops/pipelines/secrets.yml",)),
        ("mcp__filesystem__write_file", (), (".github/hooks/tool-guard.json",)),
        ("Bash", ("printf changed > .github/hooks/tool-guard.json",), ()),
        ("Bash", ("mkdir unrelated > .github/hooks/tool-guard.json",), ()),
        (
            "PowerShell",
            ("New-Item -Path .github/copilot -Name settings.json -ItemType File",),
            (),
        ),
        (
            "PowerShell",
            ("ni -Path .github/copilot,ordinary -Name settings.json -ItemType File",),
            (),
        ),
        (
            "PowerShell",
            ("New-Item -It File -Pa .github/copilot -Na settings.json",),
            (),
        ),
        (
            "PowerShell",
            (
                (
                    "New-Item -Path 'safe,child',.github/copilot "
                    "-Name settings.json -ItemType File"
                ),
            ),
            (),
        ),
        ("Bash", ("cp /dev/stdin scratch.txt <<< input > .github/hooks/x",), ()),
        ("Bash", ("mv .github/hooks saved-hooks",), ()),
        ("Bash", ("mv .github saved-github",), ()),
        ("Bash", ("mkdir .github",), ()),
        ("Bash", ("mv .claude saved-claude",), ()),
        ("Bash", ("mv .agents/hooks saved-hooks",), ()),
        ("Bash", ("mv .copilot/hooks saved-hooks",), ()),
        ("mcp__filesystem__move_file", (), (".github/hooks",)),
        ("mcp__filesystem__delete_file", (), ("pytest.ini",)),
        ("Bash", ("pre-commit install",), ()),
        ("Bash", ("apm update --global",), ()),
        ("Bash", ("apm install -g example",), ()),
        ("Bash", ("apm approve example --user",), ()),
    ],
)
def test_installed_guard_and_git_metadata_denials_take_precedence(
    tool: str, commands: tuple[str, ...], paths: tuple[str, ...]
) -> None:
    call = _GUARD["ToolCall"](tool_name=tool, commands=commands, paths=paths)

    assert _GUARD["evaluate"](_POLICY, call, {}).decision == "deny"


@pytest.mark.parametrize("command", ["uv add example", "uv remove example"])
def test_dependency_changes_that_sync_remain_operator_only(command: str) -> None:
    call = _GUARD["ToolCall"](tool_name="Bash", commands=(command,), paths=())

    assert _GUARD["evaluate"](_POLICY, call, {}).decision == "deny"


@pytest.mark.parametrize(
    ("tool", "command", "expected"),
    [
        ("cmd", r"echo safe # text & copy x .github\hooks\config.json", "deny"),
        ("cmd", "echo 'safe & copy x pytest.ini", "ask"),
        ("cmd", 'echo "^"', "allow"),
        ("cmd", "echo safe # copy x pytest.ini", "allow"),
        ("PowerShell", 'Set-Content ".github/hook`s/config.json" x', "deny"),
        ("PowerShell", 'Set-Content ".github`u{2f}hooks/config.json" x', "deny"),
        ("PowerShell", 'Set-Content "pyproject`.toml" x', "ask"),
        ("PowerShell", "Set-Content 'pyproject`.toml' x", "allow"),
        ("PowerShell", 'Set-Content "pyproject`u{2e}toml" x', "ask"),
        ("PowerShell", "Set-Content pyproject`u{2e}toml x", "ask"),
        ("PowerShell", 'Set-Content "pyproject`U{2e}toml" x', "allow"),
        ("PowerShell", 'Set-Content "pyproject``.toml" x', "allow"),
        ("PowerShell", 'Set-Content @"\npyproject`.toml\n"@ x', "ask"),
        ("PowerShell", "Set-Content @'\npyproject`.toml\n'@ x", "allow"),
        ("PowerShell", "Set-Content '.vs''code/settings.json' x", "allow"),
        ("PowerShell", 'Set-Content ".vs""code/settings.json" x', "allow"),
        ("PowerShell", "Set-Content '''.github/hooks/config.json' x", "allow"),
        ("Bash", "env cp x .github/hooks/config.json", "deny"),
        ("Bash", "env MODE=test cp x pytest.ini", "ask"),
        ("Bash", "env -u MODE cp x pytest.ini", "ask"),
        ("Bash", "LC_ALL=C cp x .github/hooks/config.json", "deny"),
        ("Bash", "MODE=test cp x pytest.ini", "ask"),
        ("Bash", "A=1 B=2 env cp x .github/hooks/config.json", "deny"),
        ("Bash", "MODE=test cat pytest.ini", "allow"),
        ("Bash", "command cp x pytest.ini", "ask"),
        ("Bash", "command -v cp", "allow"),
        ("Bash", "env cat pytest.ini", "allow"),
        ("Bash", "curl -sLo .github/hooks/config.json https://example.test", "deny"),
        ("Bash", "curl -sLopytest.ini https://example.test", "ask"),
        ("Bash", "curl -4sLopytest.ini https://example.test", "ask"),
        ("Bash", "curl -#opytest.ini https://example.test", "ask"),
        (
            "Bash",
            "curl https://example.test/one -:opytest.ini https://example.test/two",
            "ask",
        ),
        ("Bash", "curl -Afoo https://example.test/.github/hooks/config.json", "allow"),
        ("Bash", "curl -Afoo -o pytest.ini https://example.test", "ask"),
        ("Bash", "curl -c pytest.ini https://example.test", "ask"),
        ("Bash", "curl -D.github/hooks/header https://example.test", "deny"),
        ("Bash", "curl --hsts pytest.ini https://example.test", "ask"),
        ("Bash", "curl --alt-svc=.github/hooks/cache https://example.test", "deny"),
        ("Bash", "curl --libcurl=pytest.ini https://example.test", "ask"),
        ("Bash", "curl -O https://example.test/pytest.ini", "ask"),
        ("Bash", "curl -O 'https://example.test/pytest.ini?x=1'", "ask"),
        ("Bash", "curl -O 'https://example.test/data?x=pytest.ini'", "allow"),
        ("Bash", "curl -O https://example.test/.github/hooks/config.json", "allow"),
        ("Bash", "wget https://example.test/.github/hooks/config.json", "allow"),
        ("Bash", "wget -x https://example.test/.github/hooks/config.json", "deny"),
        ("Bash", "wget -r https://example.test/.github/hooks/config.json", "deny"),
        ("Bash", "wget -qmx https://example.test/.github/hooks/config.json", "deny"),
        ("Bash", "wget -p https://example.test/.github/hooks/config.json", "deny"),
        (
            "Bash",
            "wget --force-directories https://example.test/.github/hooks/config.json",
            "deny",
        ),
        (
            "Bash",
            "wget --mirror https://example.test/.github/hooks/config.json",
            "deny",
        ),
        ("Bash", "wget -O /dev/null https://example.test/pytest.ini", "allow"),
        (
            "Bash",
            "wget -x -O /dev/null https://example.test/.github/hooks/config.json",
            "allow",
        ),
        (
            "Bash",
            'curl -w "%output{.github/hooks/config.json}payload" https://example.test',
            "deny",
        ),
        (
            "Bash",
            'curl --write-out "%output{>>pytest.ini}done" https://example.test',
            "ask",
        ),
        ("Bash", "curl -sw'%output{pytest.ini}done' https://example.test", "ask"),
        ("Bash", 'curl -w "%{http_code}" https://example.test', "allow"),
        (
            "Bash",
            'curl -w "%%output{.github/hooks/config.json}text" https://example.test',
            "allow",
        ),
        ("Bash", "curl -w @format.txt https://example.test", "allow"),
        ("Bash", "printf '%s' 'gi\\\nt fetch --force origin main'", "allow"),
        ("Bash", "echo safe # '\ngi\\\nt fetch --force origin main", "deny"),
        ("PowerShell", "Write-Output ok # '\ngit fe`\ntch --force origin main", "deny"),
        ("Bash", "curl -sv https://example.test/pytest.ini", "allow"),
        ("Bash", "wget https://example.test/pytest.ini", "ask"),
        ("Bash", "wget -P .github/hooks https://example.test/config", "deny"),
        ("Bash", "wget -qP.github/hooks https://example.test/config", "deny"),
        ("Bash", "wget -P.github/workflows https://example.test/ci.yml", "ask"),
        ("Bash", "wget --spider https://example.test/pytest.ini", "allow"),
        (
            "Bash",
            "wget --spider -Afoo https://example.test/.github/hooks/config.json",
            "allow",
        ),
        ("Bash", "wget --spider -o pytest.ini https://example.test/file", "ask"),
        ("Bash", "wget --spider -a pytest.ini https://example.test/file", "ask"),
        (
            "Bash",
            "wget --spider -4qa.github/hooks/log https://example.test/file",
            "deny",
        ),
        (
            "Bash",
            "wget --spider --output-file=pytest.ini https://example.test/file",
            "ask",
        ),
        (
            "Bash",
            "wget --spider --append-output=pytest.ini https://example.test/file",
            "ask",
        ),
        (
            "Bash",
            "wget --spider --hsts-file=pytest.ini https://example.test/file",
            "ask",
        ),
        (
            "Bash",
            "wget --spider --save-cookies=.github/hooks/cookies https://example.test",
            "deny",
        ),
        (
            "Bash",
            "wget --spider --rejected-log=pytest.ini https://example.test/file",
            "ask",
        ),
        (
            "Bash",
            "wget --spider --warc-file=.github/hooks/archive https://example.test",
            "deny",
        ),
        (
            "Bash",
            "wget --spider --output-document=.github/hooks/config.json https://example.test",
            "deny",
        ),
        ("Bash", "wget --version", "allow"),
    ],
)
def test_reviewed_shell_parser_regressions(
    tool: str, command: str, expected: str
) -> None:
    call = _GUARD["ToolCall"](tool_name=tool, commands=(command,), paths=())

    assert _GUARD["evaluate"](_POLICY, call, {}).decision == expected


@pytest.mark.parametrize(
    "command",
    [
        "curl -O https://example.test/config.json",
        "wget https://example.test/config.json",
        "cp source config.json",
        "printf x > config.json",
    ],
)
def test_relative_writes_in_hook_directory_are_denied(
    command: str, tmp_path: Path
) -> None:
    directory = tmp_path / ".github" / "hooks"
    directory.mkdir(parents=True)
    call = _GUARD["ToolCall"](
        tool_name="Bash", commands=(command,), paths=(), cwd=str(directory)
    )

    assert _GUARD["evaluate"](_POLICY, call, {}).decision == "deny"


def test_relative_edit_in_configuration_directory_asks(tmp_path: Path) -> None:
    directory = tmp_path / ".vscode"
    directory.mkdir()
    call = _GUARD["ToolCall"](
        tool_name="edit", commands=(), paths=("settings.json",), cwd=str(directory)
    )

    assert _GUARD["evaluate"](_POLICY, call, {}).decision == "ask"


def test_decoded_editor_path_preserves_leading_apostrophe() -> None:
    call = _GUARD["ToolCall"](
        tool_name="edit", commands=(), paths=("'.github/hooks/config.json",)
    )

    assert _GUARD["evaluate"](_POLICY, call, {}).decision == "allow"


@pytest.mark.parametrize(
    "command",
    [
        "touch ../../notes.txt",
        "env NOTE=value touch -f ../../notes.txt",
        "printf x > ../../notes.txt",
    ],
)
def test_writes_outside_hook_directory_do_not_match_cwd(
    command: str, tmp_path: Path
) -> None:
    directory = tmp_path / ".github" / "hooks"
    directory.mkdir(parents=True)
    call = _GUARD["ToolCall"](
        tool_name="Bash", commands=(command,), paths=(), cwd=str(directory)
    )

    assert _GUARD["evaluate"](_POLICY, call, {}).decision == "allow"


def test_cwd_relative_candidates_have_a_fail_closed_size_limit() -> None:
    call = _GUARD["ToolCall"](
        tool_name="edit",
        commands=(),
        paths=("one", "two"),
        cwd="a" * (_PATH_INPUT_LIMIT // 2),
    )

    with pytest.raises(_GUARD["HookInputError"], match="cwd-relative write paths"):
        _GUARD["evaluate"](_POLICY, call, {})


def test_combined_relative_candidates_have_a_fail_closed_size_limit(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    call = _GUARD["ToolCall"](
        tool_name="Edit",
        commands=(),
        paths=("C:/repo/subdir/" + "a" * (_PATH_INPUT_LIMIT // 2 + 1),),
        cwd="C:/repo/subdir",
    )
    monkeypatch.setitem(
        _GUARD["evaluate"].__globals__, "_checkout_root", lambda _cwd: "c:/repo"
    )

    with pytest.raises(_GUARD["HookInputError"], match="Git-root-relative"):
        _GUARD["evaluate"](_POLICY, call, {})


def test_named_path_and_cwd_limit_is_checked_before_candidate_generation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cwd = str(tmp_path)
    call = _GUARD["ToolCall"](
        tool_name="Edit",
        commands=(),
        paths=("a" * (_PATH_INPUT_LIMIT - len(cwd) + 1),),
        cwd=cwd,
    )

    def unexpected_candidates(
        _paths: tuple[str, ...], _cwd: str | None
    ) -> tuple[str, ...]:
        pytest.fail("oversized input reached write-path candidate generation")

    monkeypatch.setitem(
        _GUARD["evaluate"].__globals__, "_cwd_write_paths", unexpected_candidates
    )

    with pytest.raises(_GUARD["HookInputError"], match="named paths and cwd"):
        _GUARD["evaluate"](_POLICY, call, {})


@pytest.mark.parametrize(
    ("paths", "cwd", "expected_status"),
    [
        (("C:/" + "a" * (_PATH_INPUT_LIMIT - 3),), None, 0),
        (("C:/" + "a" * (_PATH_INPUT_LIMIT - 2),), None, 2),
        (
            (
                "C:/" + "a" * (_PATH_INPUT_LIMIT // 2),
                "D:/" + "b" * (_PATH_INPUT_LIMIT // 2),
            ),
            None,
            2,
        ),
        (("C:/safe",), "C:/" + "a" * _PATH_INPUT_LIMIT, 2),
        (("C:/" + "\ufdfa" * 4000,), None, 2),
        (("file:///C:/repo/" + "%EF%B7%BA" * 4000,), None, 2),
    ],
    # Generated ids would embed the long paths and overflow Windows variables.
    ids=[
        "at-limit",
        "over-limit",
        "cumulative",
        "long-cwd",
        "normalized-expansion",
        "uri-normalized-expansion",
    ],
)
def test_named_paths_have_a_normalized_cumulative_size_limit(
    paths: tuple[str, ...], cwd: str | None, expected_status: int
) -> None:
    payload: dict[str, object] = {
        "tool_name": "Edit",
        "tool_input": {"file_paths": paths},
    }
    if cwd is not None:
        payload["cwd"] = cwd
    stdout = io.StringIO()
    stderr = io.StringIO()

    status = _GUARD["run_hook"](
        policy_path=_SCRIPTS / "git-guard.policy",
        runtime="claude",
        fail_mode="closed",
        audit_log=None,
        stdin=io.BytesIO(json.dumps(payload).encode()),
        stdout=stdout,
        stderr=stderr,
    )

    assert status == expected_status
    if expected_status:
        assert stdout.getvalue() == ""
        assert "named paths and cwd" in stderr.getvalue()
        assert paths[0] not in stderr.getvalue()


def test_repeated_absolute_pipeline_paths_stay_within_hook_budget() -> None:
    path = "C:/" + "azure-devops/steps/" * _REVIEW_PATH_REPETITIONS + "file.txt"
    call = _GUARD["ToolCall"](
        tool_name="Edit",
        commands=(),
        paths=(path, ".github/hooks/config.json"),
    )

    started = time.process_time()
    decision = _GUARD["evaluate"](_POLICY, call, {})

    assert decision.decision == "deny"
    assert time.process_time() - started < _REVIEW_CPU_SECONDS


def test_repeated_pipeline_prefixes_stay_within_hook_budget() -> None:
    path = "azure-devops-backup/" * _REVIEW_PATH_REPETITIONS + "azure-devops/ci.yml"
    call = _GUARD["ToolCall"](tool_name="Edit", commands=(), paths=(path,))

    started = time.process_time()
    decision = _GUARD["evaluate"](_POLICY, call, {})

    assert decision.decision == "ask"
    assert time.process_time() - started < _REVIEW_CPU_SECONDS


@pytest.mark.parametrize(
    ("path", "expected"),
    [
        (
            "{% if a %}" * 2000
            + "azure-pipelines.yml"
            + "{% endif %}" * 2000
            + ".jinja",
            "ask",
        ),
        (
            "src/" + "{% if x %}.github{% endif %}-client" * 1500 + "/main.py",
            "allow",
        ),
    ],
    ids=["nested-pipeline", "github-prefix-neighbor"],
)
def test_repeated_conditional_paths_stay_within_hook_budget(
    path: str, expected: str
) -> None:
    call = _GUARD["ToolCall"](tool_name="Edit", commands=(), paths=(path,))

    started = time.process_time()
    decision = _GUARD["evaluate"](_POLICY, call, {})

    assert decision.decision == expected
    assert time.process_time() - started < _REVIEW_CPU_SECONDS


@pytest.mark.parametrize(
    ("prefix", "suffix"),
    [
        ("printf x > ", ""),
        ("curl -o", " https://example.test/file"),
        ("wget --directory-prefix=", " https://example.test/file"),
    ],
)
def test_decoded_shell_file_uri_has_a_fail_closed_size_limit(
    prefix: str, suffix: str
) -> None:
    command = prefix + "file:///C:/repo/" + "%EF%B7%BA" * 4000 + suffix
    payload = {"tool_name": "Bash", "tool_input": {"command": command}}
    stdout = io.StringIO()
    stderr = io.StringIO()

    status = _GUARD["run_hook"](
        policy_path=_SCRIPTS / "git-guard.policy",
        runtime="claude",
        fail_mode="closed",
        audit_log=None,
        stdin=io.BytesIO(json.dumps(payload).encode()),
        stdout=stdout,
        stderr=stderr,
    )

    assert status == 2
    assert stdout.getvalue() == ""
    assert "shell commands exceed 65536 characters" in stderr.getvalue()
    assert command not in stderr.getvalue()


def test_oversized_path_blocks_before_denied_path_can_time_out() -> None:
    path = "C:/" + "azure-devops/steps/" * _OVERSIZED_PATH_REPETITIONS + "file.txt"
    payload = {
        "tool_name": "Edit",
        "tool_input": {"file_paths": [path, ".github/hooks/config.json"]},
    }
    stdout = io.StringIO()
    stderr = io.StringIO()

    started = time.process_time()
    status = _GUARD["run_hook"](
        policy_path=_SCRIPTS / "git-guard.policy",
        runtime="claude",
        fail_mode="closed",
        audit_log=None,
        stdin=io.BytesIO(json.dumps(payload).encode()),
        stdout=stdout,
        stderr=stderr,
    )

    assert status == 2
    assert stdout.getvalue() == ""
    assert "named paths and cwd" in stderr.getvalue()
    assert time.process_time() - started < _REVIEW_CPU_SECONDS


@pytest.mark.parametrize(
    "command",
    [
        "g\\\nit fetch --force origin main",
        "git fe\\\ntch --force origin main",
        "git fetch --for origin main",
        "git fetch --refm=+refs/heads/*:refs/tags/* origin main",
        "git fetch --prune --prune-tags origin",
        "git fetch --prune-t origin",
    ],
)
def test_reviewed_git_fetch_regressions(command: str, tmp_path: Path) -> None:
    call = _GUARD["ToolCall"](
        tool_name="Bash", commands=(command,), paths=(), cwd=str(tmp_path)
    )

    assert (
        _GUARD["evaluate"](_POLICY, call, {"AGENT_KIT_DIR": str(tmp_path)}).decision
        == "deny"
    )


@pytest.mark.parametrize(
    "command",
    [
        "uv pip -q sync requirements.txt",
        "uv tool -q install example",
        "uv pip " + "-q " * _LONG_OPTION_COUNT + "sync requirements.txt",
        "uv --color never tool " + "-q " * _LONG_OPTION_COUNT + "install example",
        "uv --color never pip " + "-q " * _LONG_OPTION_COUNT + "sync requirements.txt",
        "uv --directory tool tool install example",
        "uv --directory tool tool " + "-q " * _LONG_OPTION_COUNT + "install example",
        "uv --cache-dir tool tool install example",
        "uv --config-file tool tool install example",
        "uv --directory=tool tool install example",
        "uv --project pip pip install example",
        "uv --color never --directory tool tool install example",
        "uv --directory run run python app.py",
        "uv " + "-q " * _LONG_OPTION_COUNT + "sync",
        "uv run --no-sync "
        + "-q " * _LONG_RUN_OPTION_COUNT
        + "-w example python app.py",
        "uv tool upgrade ruff",
        "npm update",
        "npm " + "-q " * _LONG_OPTION_COUNT + "update",
        "pip " + "-q " * _LONG_OPTION_COUNT + "install example",
        "python -mpipx run example",
        "python -m pipx upgrade ruff",
    ],
)
def test_reviewed_dependency_denial_regressions(command: str) -> None:
    call = _GUARD["ToolCall"](tool_name="Bash", commands=(command,), paths=())

    assert _GUARD["evaluate"](_POLICY, call, {}).decision == "deny"


@pytest.mark.parametrize(
    ("command", "expected"),
    [
        ("uv -q add --no-sync example", "ask"),
        ("uv --color never add --no-sync example", "ask"),
        ("uv --directory tool add --no-sync example", "ask"),
        # Over the 20-option bound, uv commands fail closed to keep matching linear.
        ("uv " + "-q " * _LONG_OPTION_COUNT + "add --no-sync example", "deny"),
        ("uv -q lock", "ask"),
        ("uv -q init", "ask"),
        ("uv -q lock --check", "allow"),
        ("uv run " + "-q " * _LONG_RUN_OPTION_COUNT + "--no-sync pytest", "deny"),
        ("uv pip -q list", "allow"),
        ("uv tool -q list", "allow"),
        ("uv --directory tool tool list", "allow"),
        ("uv --directory lock lock --check", "allow"),
        (
            "uv --color never tool " + "-q " * (_DEPENDENCY_OPTION_LIMIT - 1) + "list",
            "allow",
        ),
        (
            "uv --color never tool " + "-q " * _DEPENDENCY_OPTION_LIMIT + "list",
            "deny",
        ),
        ("npm outdated", "allow"),
        ("python -m pipx list", "allow"),
    ],
)
def test_reviewed_generator_and_read_only_neighbors(
    command: str, expected: str
) -> None:
    call = _GUARD["ToolCall"](tool_name="Bash", commands=(command,), paths=())

    assert _GUARD["evaluate"](_POLICY, call, {}).decision == expected


@pytest.mark.parametrize(
    ("command", "expected"),
    [
        ("uv " + "-q " * _SAFE_OPTION_COUNT + "add --no-sync x", "ask"),
        (
            "uv run " + "-q " * _SAFE_OPTION_COUNT + "--no-sync pytest",
            "allow",
        ),
        ("uv " + "-q " * (_DEPENDENCY_OPTION_LIMIT - 1) + "add --no-sync x", "deny"),
        (
            "uv run " + "-q " * (_DEPENDENCY_OPTION_LIMIT - 1) + "--no-sync pytest",
            "deny",
        ),
    ],
)
def test_dependency_option_limit_fails_closed(command: str, expected: str) -> None:
    call = _GUARD["ToolCall"](tool_name="Bash", commands=(command,), paths=())

    assert _GUARD["evaluate"](_POLICY, call, {}).decision == expected


@pytest.mark.parametrize(
    ("prefix", "repetitions"),
    [
        (
            "uv " + "-q " * (_DEPENDENCY_OPTION_LIMIT - 1) + "unknown ",
            _REVIEW_DEPENDENCY_REPETITIONS,
        ),
        (
            "uv --color never tool "
            + "-q " * (_DEPENDENCY_OPTION_LIMIT - 1)
            + "unknown ",
            _REVIEW_NESTED_DEPENDENCY_REPETITIONS,
        ),
        (
            "uv --directory tool tool "
            + "-q " * (_DEPENDENCY_OPTION_LIMIT - 1)
            + "unknown ",
            _REVIEW_DIRECTORY_DEPENDENCY_REPETITIONS,
        ),
    ],
)
def test_repeated_dependency_prefixes_stay_within_hook_budget(
    prefix: str, repetitions: int
) -> None:
    call = _GUARD["ToolCall"](
        tool_name="Bash",
        commands=(prefix * repetitions,),
        paths=(),
    )

    started = time.process_time()
    decision = _GUARD["evaluate"](_POLICY, call, {})

    assert decision.decision == "allow"
    assert time.process_time() - started < _REVIEW_CPU_SECONDS


def test_reviewed_repeated_apm_commands_stay_within_hook_budget() -> None:
    command = "apm lock " * _REVIEW_APM_REPETITIONS + "; printf x > pytest.ini"
    call = _GUARD["ToolCall"](tool_name="Bash", commands=(command,), paths=())

    started = time.process_time()
    decision = _GUARD["evaluate"](_POLICY, call, {})

    assert decision.decision == "ask"
    assert time.process_time() - started < _REVIEW_CPU_SECONDS


def test_repeated_powershell_options_stay_within_hook_budget() -> None:
    command = (
        "New-Item "
        + "-unknown " * _REVIEW_APM_REPETITIONS
        + "-Path azure-devops/steps -Name ci.yml -ItemType File"
    )
    call = _GUARD["ToolCall"](tool_name="PowerShell", commands=(command,), paths=())

    started = time.process_time()
    decision = _GUARD["evaluate"](_POLICY, call, {})

    assert decision.decision == "ask"
    assert time.process_time() - started < _REVIEW_CPU_SECONDS


def test_shared_guidance_requires_authorization_and_preserves_correct_comments() -> (
    None
):
    instruction = " ".join(
        (_SCRIPTS.parents[1] / "instructions" / "kit-safety.instructions.md")
        .read_text(encoding="utf-8")
        .split()
    )
    project_policy = (_SCRIPTS.parents[4] / "AGENTS.md").read_text(encoding="utf-8")

    assert "explicit user authorization" in instruction
    assert "including generated changes" in instruction
    assert (
        "general implementation, cleanup or modernization is not consent" in instruction
    )
    assert "Preserve correct existing comments" in instruction
    assert "related change makes them inaccurate" in instruction
    assert "explicitly authorizes that area" in project_policy
    assert "Preserve correct existing comments" in project_policy
