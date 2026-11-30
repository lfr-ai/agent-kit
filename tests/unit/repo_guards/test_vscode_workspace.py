"""Workspace editor settings match the repository toolchain without hiding source."""

from itertools import combinations
import json
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[3]


def _json(name: str) -> dict[str, object]:
    value = json.loads((_ROOT / ".vscode" / name).read_text(encoding="utf-8"))
    assert isinstance(value, dict)
    return value


def test_settings_follow_the_documented_section_order() -> None:
    keys = list(_json("settings.json"))
    representatives = [
        "python.defaultInterpreterPath",
        "ruff.configurationPreference",
        "editor.formatOnSave",
        "[python]",
        "files.associations",
        "chat.useClaudeMdFile",
        "search.exclude",
    ]
    positions = [keys.index(key) for key in representatives]
    assert positions == sorted(positions)


def test_package_sources_inherit_the_root_editorconfig() -> None:
    """A nested ``root = true`` file would hide the toolkit rules from templates."""
    assert list((_ROOT / "packages").rglob(".editorconfig")) == []


_DERIVED_SETTINGS = (
    _ROOT / "packages/shared/.apm/skills/kit-editor/assets/settings.json.template",
    _ROOT / "packages/starter/template/.vscode/settings.json",
)
_DERIVED_EXTENSIONS = (
    _ROOT / "packages/shared/.apm/skills/kit-editor/assets/extensions.json.template",
    _ROOT / "packages/starter/template/.vscode/extensions.json.jinja",
)


def test_portable_settings_follow_the_workspace_structure() -> None:
    """The kit-editor template and starter workspace reuse the repository layout."""
    workspace = list(_json("settings.json"))
    for settings_path, extensions_path in zip(
        _DERIVED_SETTINGS, _DERIVED_EXTENSIONS, strict=True
    ):
        settings = json.loads(settings_path.read_text(encoding="utf-8"))
        assert isinstance(settings, dict)
        keys = list(settings)
        shared = [key for key in workspace if key in settings]
        assert [key for key in keys if key in shared] == shared, settings_path.name
        for prefix in ("python.", "ruff.", "ty.", "files.", "chat.", "["):
            if any(key.startswith(prefix) for key in keys):
                assert _is_contiguous(keys, prefix), (settings_path.name, prefix)
        # Extension ids are matched case-insensitively in rendered or Jinja text.
        extensions = extensions_path.read_text(encoding="utf-8").casefold()
        for key, value in settings.items():
            if key.startswith("[") and isinstance(value, dict):
                formatter = value.get("editor.defaultFormatter")
                assert isinstance(formatter, str), (settings_path.name, key)
                assert formatter.startswith("vscode.") or (
                    f'"{formatter.casefold()}"' in extensions
                ), (settings_path.name, key)
        assert settings.get("[python]", {}).get("editor.codeActionsOnSave") == {
            "source.fixAll.ruff": "explicit",
            "source.organizeImports.ruff": "explicit",
        }


def _is_contiguous(keys: list[str], prefix: str) -> bool:
    positions = [index for index, key in enumerate(keys) if key.startswith(prefix)]
    return positions == list(range(positions[0], positions[-1] + 1))


def test_markdown_hard_breaks_survive_save() -> None:
    """EditorConfig cannot override a global trim in VS Code (editorconfig-vscode#153)."""
    for path in (_ROOT / ".vscode/settings.json", *_DERIVED_SETTINGS):
        settings = json.loads(path.read_text(encoding="utf-8"))
        markdown = settings["[markdown]"]
        assert markdown["files.trimTrailingWhitespace"] is False, path.name


def test_settings_namespaces_stay_grouped() -> None:
    """Each settings namespace reads as one block; exclude maps share one order."""
    settings = _json("settings.json")
    keys = list(settings)
    for prefix in ("python.", "ruff.", "ty.", "files.", "terraform.", "chat."):
        assert _is_contiguous(keys, prefix), prefix
    exclude_maps = ("files.exclude", "files.watcherExclude", "search.exclude")
    assert [key for key in keys if key in exclude_maps] == list(exclude_maps)
    orders: list[list[str]] = []
    for key in exclude_maps:
        patterns = settings[key]
        assert isinstance(patterns, dict)
        orders.append([pattern.removesuffix("/**") for pattern in patterns])
    for first, second in combinations(orders, 2):
        shared = set(first) & set(second)
        assert [pattern for pattern in first if pattern in shared] == [
            pattern for pattern in second if pattern in shared
        ]


def test_canonical_sources_and_lockfiles_remain_visible() -> None:
    settings = _json("settings.json")
    for key in ("files.exclude", "search.exclude", "files.watcherExclude"):
        patterns = settings[key]
        assert isinstance(patterns, dict)
        for source in (
            ".apm",
            "packages",
            "src",
            "tests",
            "scripts",
            ".agents/knowledge-base",
            "uv.lock",
            "apm.lock.yaml",
            ".coveragerc",
        ):
            assert not any(
                patterns.get(pattern) is True
                for pattern in (source, f"**/{source}", f"**/{source}/**")
            ), (key, source)
    for setting in ("files.exclude", "files.watcherExclude"):
        patterns = settings[setting]
        assert isinstance(patterns, dict)
        for tree in (".agents/skills", ".claude/skills"):
            assert patterns.get(f"**/{tree}") is not True
            assert patterns.get(f"**/{tree}/**") is not True


def test_generated_outputs_are_read_only_in_the_editor() -> None:
    """Generators refresh their outputs; authored sources stay editable."""
    readonly = _json("settings.json")["files.readonlyInclude"]
    assert isinstance(readonly, dict)
    assert all(value is True for value in readonly.values())
    for generated in (
        ".agents/skills/**",
        ".claude/skills/**",
        ".claude/rules/**",
        ".claude/agents/**",
        ".github/agents/**",
        ".github/instructions/**",
        "profiles/**",
        "apm.lock.yaml",
        "uv.lock",
        "bun.lock",
    ):
        assert f"**/{generated}" in readonly, generated
    for source in (".apm", "packages", "src", "tests", "scripts", ".github/hooks"):
        prefix = f"{source}/"
        stripped = [pattern.removeprefix("**/") for pattern in readonly]
        assert not any(pattern.startswith(prefix) for pattern in stripped), source


def test_language_formatters_have_a_declared_provider() -> None:
    settings = _json("settings.json")
    extensions = _json("extensions.json")
    recommended = extensions["recommendations"]
    unwanted = extensions["unwantedRecommendations"]
    assert isinstance(recommended, list)
    assert isinstance(unwanted, list)
    assert all(isinstance(name, str) for name in [*recommended, *unwanted])
    assert not set(recommended) & set(unwanted)
    assert "ms-azuretools.vscode-containers" in recommended
    assert {"charliermarsh.ruff", "astral-sh.ty", "ms-python.python"} <= set(
        recommended
    )
    # Ruff and ty own linting, formatting, imports and types; competitors stay off.
    assert {
        "ms-python.black-formatter",
        "ms-python.autopep8",
        "ms-python.flake8",
        "ms-python.isort",
        "ms-python.mypy-type-checker",
        "ms-python.pylint",
        "ms-python.vscode-pylance",
        "ms-pyright.pyright",
    } <= set(unwanted)
    assert unwanted == sorted(unwanted)
    for language in (
        "python",
        "json",
        "jsonc",
        "yaml",
        "azure-pipelines",
        "toml",
        "bicep",
        "bicep-params",
        "terraform",
        "terraform-test",
        "markdown",
    ):
        configuration = settings[f"[{language}]"]
        assert isinstance(configuration, dict)
        formatter = configuration["editor.defaultFormatter"]
        assert isinstance(formatter, str)
        assert formatter.startswith("vscode.") or formatter.casefold() in {
            name.casefold() for name in recommended
        }
    python = settings["[python]"]
    assert isinstance(python, dict)
    assert python["editor.codeActionsOnSave"] == {
        "source.fixAll.ruff": "explicit",
        "source.organizeImports.ruff": "explicit",
    }


def test_infrastructure_and_pipeline_files_use_their_own_tooling() -> None:
    settings = _json("settings.json")
    recommended = _json("extensions.json")["recommendations"]
    assert isinstance(recommended, list)
    assert {
        "hashicorp.hcl",
        "hashicorp.terraform",
        "ms-azure-devops.azure-pipelines",
        "ms-azuretools.vscode-bicep",
    } <= set(recommended)
    for language in ("bicep", "bicep-params"):
        assert settings[f"[{language}]"] == {
            "editor.defaultFormatter": "ms-azuretools.vscode-bicep"
        }
    # terraform fmt formats whole files, which is the formatOnSaveMode default.
    terraform_languages = {key for key in settings if key.startswith("[terraform")}
    assert terraform_languages == {"[terraform]", "[terraform-test]"}
    for language in terraform_languages:
        assert settings[language] == {"editor.defaultFormatter": "hashicorp.terraform"}
    # Pipelines are YAML, so they share its formatter and 120-column ruler.
    assert settings["[azure-pipelines]"] == {
        "editor.defaultFormatter": "redhat.vscode-yaml",
        "editor.rulers": [120],
    }
    associations = settings["files.associations"]
    assert isinstance(associations, dict)
    pipelines = [
        pattern
        for pattern, language in associations.items()
        if language == "azure-pipelines"
    ]
    assert pipelines == ["**/packages/delivery/azure-devops/**/*.yml"]
    for pattern in pipelines:
        assert any(_ROOT.glob(pattern.removeprefix("**/"))), pattern
    # Enhanced validation and hidden reference lenses are the extension defaults.
    assert settings.get("terraform.validation.enableEnhancedValidation", True)
    assert settings["terraform.experimentalFeatures.validateOnSave"] is True
    assert not settings.get("terraform.codelens.referenceCount", False)
    assert settings["terraform.languageServer.indexing.ignoreDirectoryNames"] == [
        ".terraform"
    ]
    # The Terraform MCP server is an opt-in package and is off by default.
    assert settings.get("terraform.mcp.server.enable", False) is False
    watched = settings["files.watcherExclude"]
    searched = settings["search.exclude"]
    excluded = settings["files.exclude"]
    assert isinstance(watched, dict)
    assert isinstance(searched, dict)
    assert isinstance(excluded, dict)
    assert watched["**/.terraform/**"] is True
    assert searched["**/.terraform"] is True
    # search.exclude inherits every files.exclude pattern; repeating one is noise.
    assert not searched.keys() & excluded.keys()
    # Coverage output is watched-excluded; parallel shards live under build/.
    for pattern in ("**/.coverage", "**/coverage.xml"):
        assert watched[pattern] is True, pattern


def test_workspace_does_not_import_machine_or_legacy_settings() -> None:
    settings = _json("settings.json")
    forbidden = {
        "terminal.integrated.profiles.windows",
        "terminal.integrated.defaultProfile.windows",
        "terminal.external.windowsExec",
        "python-envs.terminal.autoActivationType",
        "chat.agentSkillsLocations",
        "chat.agentFilesLocations",
        "chat.instructionsFilesLocations",
        "chat.promptFilesLocations",
        "chat.hookFilesLocations",
        "chat.mcp.autoStart",
        "chat.enabledPlugins",
        "chat.plugins.marketplaces",
        "git.enableSmartCommit",
        "git.confirmSync",
        "pgsql.connections",
        # Deprecated: the Ruff extension always uses its native server.
        "ruff.nativeServer",
    }
    assert not forbidden & settings.keys()
    associations = settings["files.associations"]
    assert isinstance(associations, dict)
    assert associations["*.json.template"] == "json"


def test_workspace_omits_values_owned_by_defaults_or_editorconfig() -> None:
    """Defaults and EditorConfig rules are not repeated as workspace settings."""
    settings = _json("settings.json")
    redundant = {
        "files.encoding",
        "terraform.codelens.referenceCount",
        "terraform.validation.enableEnhancedValidation",
        "chat.useClaudeHooks",
        "python.testing.unittestEnabled",
        "python.testing.cwd",
        "ruff.importStrategy",
        "ruff.configuration",
        "ty.importStrategy",
        "terraform.mcp.server.enable",
    }
    assert not redundant & settings.keys()
    for path in _DERIVED_SETTINGS:
        derived = json.loads(path.read_text(encoding="utf-8"))
        assert not redundant & derived.keys(), path.name
    for key, value in settings.items():
        if key.startswith("[") and isinstance(value, dict):
            assert "editor.tabSize" not in value, key
            assert "editor.formatOnSaveMode" not in value, key


def test_debug_configuration_runs_tests_without_a_public_cli() -> None:
    launch = _json("launch.json")
    configurations = launch["configurations"]
    assert isinstance(configurations, list)
    assert configurations == [
        {
            "name": "Debug current test file",
            "type": "debugpy",
            "request": "launch",
            "module": "pytest",
            # Run tests in the debugged process so breakpoints are hit.
            "args": ["${file}", "-n", "0"],
        }
    ]
    assert "inputs" not in launch


def test_editor_tasks_are_manual_unique_wrappers() -> None:
    tasks = _json("tasks.json")["tasks"]
    assert isinstance(tasks, list)
    assert len({task["label"] for task in tasks}) == len(tasks)
    assert all(
        task["type"] == "process" and task["command"] == "task" for task in tasks
    )
    assert all("options" not in task for task in tasks)
    assert all("runOptions" not in task for task in tasks)
    assert all(len(task["args"]) == 1 for task in tasks)
    targets = {task["args"][0] for task in tasks}
    assert {"bootstrap", "check", "verify"} <= targets
    builds = [task for task in tasks if task.get("group", {}).get("kind") == "build"]
    assert [(task["args"], task["group"]["isDefault"]) for task in builds] == [
        (["verify"], True)
    ]
