"""Exercise the optional starter API scaffold offline, without installing anything."""

import ast
from configparser import ConfigParser
from dataclasses import fields
from importlib.metadata import packages_distributions
import json
import os
from pathlib import Path
import re
import runpy
import shlex
import shutil
import subprocess
import sys
import tomllib

import pytest
from tests.integration.starter.rendering import Renders
import yaml

from agent_kit.infrastructure.apm import APM_VERSION
from platform_kit_runtime import RuntimeConfig

_ROOT = Path(__file__).resolve().parents[3]
_PINS = runpy.run_path(
    str(_ROOT / "packages/shared/.apm/skills/kit-verify-change/assets/check_pins.py")
)
_TIMEOUT_SECONDS = 180
_COMMIT = "1234567890abcdef1234567890abcdef12345678"
_STAGES = 2  # locked build stage, then the slim runtime stage
_MODULE = "app"
# Installed capability files that the service checks must not lint or collect.
_UNCHECKED = "import sys\nimport os\ndef test_probe():\n    assert False\n"
_KIT_CI = "lfr-ai/agent-kit/.github/workflows/delivery-python-ci.yml"
_SHA_PINNED = re.compile(r"^[\w.-]+/[\w./-]+@[0-9a-f]{40}$")
_DIGEST = re.compile(r"@sha256:[0-9a-f]{64}$")
_COOLDOWN_DAYS = 14  # documented release-settling window for version updates
_FOUNDATION = {
    ".copier-answers.yml",
    ".editorconfig",
    ".gitattributes",
    ".gitignore",
    ".jscpd.json",
    ".vscode/extensions.json",
    ".vscode/settings.json",
    ".vscode/tasks.json",
    "README.md",
    "Taskfile.yml",
    "apm-policy.yml",
    "apm.yml",
    "pyproject.toml",
    "scripts/check_chat_settings.py",
    "scripts/check_workspace.py",
}
# ci=github (the default) gives every project gated, automatic dependency updates.
_DEPENDENCY_UPDATES = {
    ".github/dependabot.yml",
    ".github/rulesets/main.json",
    ".github/workflows/ci.yml",
    ".github/workflows/dependabot-auto-merge.yml",
}
_SCAFFOLD = {
    ".dockerignore",
    ".env.example",
    ".env.dev.example",
    ".env.test.example",
    ".env.staging.example",
    ".env.prod.example",
    ".github/dependabot.yml",
    ".github/rulesets/main.json",
    ".github/workflows/ci.yml",
    ".github/workflows/dependabot-auto-merge.yml",
    ".github/workflows/image.yml",
    ".vscode/launch.json",
    "Dockerfile",
    "compose.override.yaml",
    "compose.yaml",
    "pytest.ini",
    "redocly.yaml",
    "ruff.toml",
    "src/app/__init__.py",
    "src/app/main.py",
    "src/app/logging.py",
    "src/app/settings.py",
    "tests/test_health.py",
    "tests/test_settings.py",
    "tests/conftest.py",
}
_ENV_PREFIX = "APP_"
_IAC_EXTENSIONS = {"hashicorp.terraform", "ms-azuretools.vscode-bicep"}
_CI_EXTENSIONS = {"github.vscode-github-actions", "ms-azure-devops.azure-pipelines"}


@pytest.fixture(scope="module")
def foundation(renders: Renders) -> Path:
    return renders.shared({"project_name": "example-app"})


@pytest.fixture(scope="module")
def scaffold(renders: Renders) -> Path:
    return renders.shared(
        {"project_name": "example-app", "service": "api", "kit_commit": _COMMIT}
    )


def _files(root: Path) -> set[str]:
    return {
        path.relative_to(root).as_posix() for path in root.rglob("*") if path.is_file()
    }


def _text(root: Path, relative: str) -> str:
    return (root / relative).read_text(encoding="utf-8")


def _run(arguments: list[str], cwd: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(  # noqa: S603 - resolved executables; fixed offline arguments
        arguments,
        cwd=cwd,
        env={
            **os.environ,
            "PYTHONPATH": "src",
            "PYTHONDONTWRITEBYTECODE": "1",
            "PYTEST_DEBUG_TEMPROOT": str(cwd),
        },
        capture_output=True,
        text=True,
        check=False,
        timeout=_TIMEOUT_SECONDS,
    )


def test_default_service_renders_only_onboarding_files(foundation: Path) -> None:
    assert _files(foundation) == _FOUNDATION | _DEPENDENCY_UPDATES
    answers = yaml.safe_load(_text(foundation, ".copier-answers.yml"))
    assert answers["service"] == "none"
    assert _text(foundation, "pyproject.toml") == (
        "[project]\n"
        'name = "example-app"\n'
        'version = "0.1.0"\n'
        'requires-python = ">=3.13"\n'
        "\n"
        "[dependency-groups]\n"
        f'dev = ["apm-cli=={APM_VERSION}"]\n'
        "\n"
        "[tool.uv]\n"
        "# The floor provides the preview `uv audit` the checks run; the cap keeps"
        " every machine on the tested uv minor.\n"
        'required-version = ">=0.12.0,<0.14"\n'
    )
    assert _text(foundation, ".gitignore") == (
        "# uv, Ruff and pytest already ignore their own .venv and cache folders.\n"
        "apm_modules/\n__pycache__/\n"
    )
    taskfile = _text(foundation, "Taskfile.yml")
    assert "--policy ./apm-policy.yml\n\n  ci:\n" in taskfile
    assert (
        "      - task: verify\n      - task: duplication\n\n  duplication:\n"
        in taskfile
    )
    assert list(yaml.safe_load(taskfile)["tasks"])[-1] == "duplication"
    assert taskfile.endswith(" -c .jscpd.json --silent .\n")
    image = taskfile.rsplit("ghcr.io/kucherenko/jscpd:", 1)[1].split(" ", 1)[0]
    workflow = _text(foundation, ".github/workflows/ci.yml")
    assert f"ghcr.io/kucherenko/jscpd:{image} -c .jscpd.json --silent ." in workflow
    assert "ruff" not in taskfile
    assert "pytest" not in taskfile
    readme = _text(foundation, "README.md")
    assert "hosted on GitHub or Azure DevOps.\n\n## Dependency updates\n" in readme
    assert readme.endswith("re-import the ruleset.\n")
    assert "## Application service" not in readme
    editor = json.loads(_text(foundation, ".vscode/extensions.json"))
    assert _CI_EXTENSIONS.isdisjoint(editor["recommendations"])


def test_library_answers_do_not_record_a_service(renders: Renders) -> None:
    destination = renders.shared({"project_name": "example-app", "kind": "library"})
    answers = yaml.safe_load(_text(destination, ".copier-answers.yml"))
    assert "service" not in answers
    assert _files(destination) == _FOUNDATION | _DEPENDENCY_UPDATES


@pytest.mark.parametrize("service", ["none", "api"])
def test_every_render_pins_lf_line_endings_for_editors_and_git(
    renders: Renders, service: str
) -> None:
    destination = renders.shared({"service": service, "kit_commit": _COMMIT})
    editor = ConfigParser()
    editor.read_string("[root]\n" + _text(destination, ".editorconfig"))
    assert editor["root"]["root"] == "true"
    assert editor["*"]["end_of_line"] == "lf"
    assert editor["*.py"]["max_line_length"] == "88"
    assert editor["*.md"]["trim_trailing_whitespace"] == "false"
    attributes = _text(destination, ".gitattributes").splitlines()
    assert "* text=auto eol=lf" in attributes


def test_real_environment_files_are_ignored_but_examples_are_trackable(
    scaffold: Path, tmp_path: Path
) -> None:
    git = shutil.which("git")
    assert git is not None
    shutil.copyfile(scaffold / ".gitignore", tmp_path / ".gitignore")
    assert _run([git, "init", "--quiet"], tmp_path).returncode == 0
    working = {
        ".env",
        *(f".env.{stage}" for stage in ("dev", "test", "staging", "prod")),
    }
    examples = {f"{name}.example" for name in working}
    result = _run(
        [git, "check-ignore", "--no-index", *sorted(working | examples)], tmp_path
    )
    assert result.returncode == 0, result.stderr
    assert set(result.stdout.splitlines()) == working


def test_api_service_adds_only_the_minimal_scaffold(scaffold: Path) -> None:
    assert _files(scaffold) == _FOUNDATION | _SCAFFOLD
    answers = yaml.safe_load(_text(scaffold, ".copier-answers.yml"))
    assert answers["service"] == "api"
    assert _text(scaffold, ".gitignore").endswith(
        ".env\n.env.*\n!.env.example\n!.env.*.example\n"
        "# `task api:lint` regenerates the OpenAPI export from the app.\nopenapi.json\n"
    )
    main = _text(scaffold, "src/app/main.py")
    assert "from app.settings import load_settings" in main
    assert "probes=()" in main
    assert "RuntimeConfig" not in main
    readme = _text(scaffold, "README.md")
    for heading in [
        "### Configuration",
        "### Run locally",
        "### Test",
        "### Build the image",
        "### Deployment boundaries",
    ]:
        assert heading in readme
    assert "uvicorn app.main:app" in readme


@pytest.mark.parametrize("kind", ["backend", "fullstack"])
def test_api_explicit_no_iac_emits_no_infrastructure(
    renders: Renders, kind: str
) -> None:
    destination = renders.shared(
        {"kind": kind, "service": "api", "iac": "none", "kit_commit": _COMMIT}
    )
    answers = yaml.safe_load(_text(destination, ".copier-answers.yml"))
    assert answers["service"] == "api"
    assert answers["iac"] == "none"
    manifest = yaml.safe_load(_text(destination, "apm.yml"))
    assert manifest["dependencies"]["apm"] == [
        f"lfr-ai/agent-kit/profiles/starters/{kind}#v0.1.0"
    ]
    assert _files(destination) == _FOUNDATION | _SCAFFOLD
    editor = json.loads(_text(destination, ".vscode/extensions.json"))
    assert _IAC_EXTENSIONS.isdisjoint(editor["recommendations"])


def test_api_dependabot_refreshes_every_pin_the_scaffold_ships(
    renders: Renders, scaffold: Path
) -> None:
    config = yaml.safe_load(_text(scaffold, ".github/dependabot.yml"))
    assert config["version"] == 2
    updates = {item["package-ecosystem"]: item for item in config["updates"]}
    assert set(updates) == {"github-actions", "docker", "uv"}
    for item in updates.values():
        assert item["directory"] == "/"
        assert item["schedule"]["interval"] == "weekly"
        assert item["cooldown"]["default-days"] == _COOLDOWN_DAYS
        assert item["groups"]
    # Each ecosystem has a generated pin to maintain at the configured directory.
    assert _DIGEST.search(_text(scaffold, "Dockerfile").split("FROM ")[1].split()[0])
    assert (scaffold / "pyproject.toml").is_file()
    assert _SHA_PINNED.match(
        yaml.safe_load(_text(scaffold, ".github/workflows/image.yml"))["jobs"]["image"][
            "steps"
        ][0]["uses"]
    )

    services = renders.shared(
        {
            "service": "api",
            "iac": "none",
            "data": "postgresql",
            "cache": "redis",
            "kit_commit": _COMMIT,
        }
    )
    compose_images = [
        service["image"]
        for service in yaml.safe_load(_text(services, "compose.yaml"))[
            "services"
        ].values()
        if "image" in service
    ]
    assert len(compose_images) == 2
    assert all(_DIGEST.search(image) for image in compose_images)
    compose = {
        item["package-ecosystem"]: item
        for item in yaml.safe_load(_text(services, ".github/dependabot.yml"))["updates"]
    }["docker-compose"]
    assert compose["directory"] == "/"
    assert compose["cooldown"]["default-days"] == _COOLDOWN_DAYS
    assert compose["groups"]

    azure = renders.shared(
        {
            "service": "api",
            "ci": "azure-devops",
            "iac": "none",
            "kit_commit": _COMMIT,
            "project_name": "example-app",
        }
    )
    assert not (azure / ".github").exists()
    automerge = _text(services, ".github/workflows/dependabot-auto-merge.yml")
    assert "--auto --squash --match-head-commit" in automerge


@pytest.mark.parametrize(
    ("iac", "extension"),
    [
        ("bicep", "ms-azuretools.vscode-bicep"),
        ("terraform", "hashicorp.terraform"),
    ],
)
def test_selected_iac_recommends_only_its_editor_extension(
    renders: Renders, iac: str, extension: str
) -> None:
    destination = renders.shared({"service": "api", "iac": iac, "kit_commit": _COMMIT})
    editor = json.loads(_text(destination, ".vscode/extensions.json"))
    assert _IAC_EXTENSIONS.intersection(editor["recommendations"]) == {extension}
    assert _files(destination) >= _FOUNDATION | _SCAFFOLD


def test_api_editor_recommends_only_applicable_tools(scaffold: Path) -> None:
    editor = json.loads(_text(scaffold, ".vscode/extensions.json"))
    recommended = set(editor["recommendations"])
    assert {
        "charliermarsh.ruff",
        "github.vscode-github-actions",
        "ms-azuretools.vscode-containers",
        "ms-python.python",
    } <= recommended
    assert _IAC_EXTENSIONS.isdisjoint(recommended)
    assert "ms-azure-devops.azure-pipelines" not in recommended
    assert {"ms-playwright.playwright", "vitest.explorer"}.isdisjoint(recommended)
    assert "ms-azuretools.vscode-docker" in editor["unwantedRecommendations"]


@pytest.mark.parametrize(
    ("ci", "extension"),
    [
        ("github", "github.vscode-github-actions"),
        ("azure-devops", "ms-azure-devops.azure-pipelines"),
    ],
)
def test_selected_ci_recommends_only_its_pipeline_extension(
    renders: Renders, ci: str, extension: str
) -> None:
    destination = renders.shared(
        {"service": "api", "ci": ci, "iac": "none", "kit_commit": _COMMIT}
    )
    editor = json.loads(_text(destination, ".vscode/extensions.json"))
    assert _CI_EXTENSIONS.intersection(editor["recommendations"]) == {extension}


def test_api_has_one_debug_launch_matching_the_dev_task(scaffold: Path) -> None:
    (launch,) = json.loads(_text(scaffold, ".vscode/launch.json"))["configurations"]
    assert (launch["type"], launch["module"]) == ("debugpy", "uvicorn")
    assert launch["args"][0] == f"{_MODULE}.main:app"
    # Compare against the command Task runs, with the task's named vars resolved.
    start = yaml.safe_load(_text(scaffold, "Taskfile.yml"))["tasks"]["start"]
    command = start["cmds"][-1]
    for name, value in start.get("vars", {}).items():
        command = command.replace(f"{{{{.{name}}}}}", str(value))
    assert " ".join(launch["args"]) in command
    assert launch["args"][launch["args"].index("--reload-dir") + 1] == "src"


def test_api_tools_use_dedicated_configuration_files(scaffold: Path) -> None:
    project = tomllib.loads(_text(scaffold, "pyproject.toml"))
    assert set(project["tool"]) == {"uv"}
    ruff = tomllib.loads(_text(scaffold, "ruff.toml"))
    toolkit = tomllib.loads(_text(_ROOT, "ruff.toml"))
    # The service shares the toolkit's rule set and import policy, not its limits.
    assert ruff["format"] == toolkit["format"]
    lint, toolkit_lint = ruff["lint"], toolkit["lint"]
    for key in (
        "preview",
        "explicit-preview-rules",
        "ignore",
        "flake8-import-conventions",
        "flake8-tidy-imports",
        "flake8-unused-arguments",
    ):
        assert lint[key] == toolkit_lint[key], key
    # Django adds its own family without dropping any inherited toolkit selectors.
    assert set(lint["extend-select"]) == set(toolkit_lint["extend-select"]) | {"DJ"}
    assert lint["pydocstyle"] == {"convention": "google"}
    assert "target-version" not in ruff
    assert {"pylint", "mccabe", "isort"}.isdisjoint(lint)
    assert {"apm_modules", ".agents/skills", ".claude", ".github"} <= set(
        ruff["extend-exclude"]
    )
    tests_ignored = lint["per-file-ignores"].pop("tests/**")
    assert tests_ignored == toolkit_lint["per-file-ignores"]["tests/**"]
    assert lint["per-file-ignores"] == {"scripts/**": ["INP001", "T201"]}
    pytest_config = ConfigParser()
    pytest_config.read_string(_text(scaffold, "pytest.ini"))
    assert pytest_config.sections() == ["pytest"]
    settings = dict(pytest_config["pytest"])
    markers = settings.pop("markers").strip().splitlines()
    assert settings == {
        "strict": "true",
        "filterwarnings": "error",
        "testpaths": "tests",
        "tmp_path_retention_policy": "failed",
    }
    assert {marker.partition(":")[0].strip() for marker in markers} == {
        "integration",
        "slow",
    }


@pytest.mark.parametrize("service", ["none", "api"])
def test_generated_workspace_bounds_watchers_and_checks_synced_paths(
    renders: Renders, service: str
) -> None:
    destination = renders.shared({"service": service, "kit_commit": _COMMIT})
    settings = json.loads(_text(destination, ".vscode/settings.json"))
    for folder in (".venv", ".tox", "node_modules", "build", "dist", ".terraform"):
        assert settings["files.watcherExclude"][f"**/{folder}/**"]
    # VS Code's default search.exclude already skips node_modules.
    assert "**/node_modules" not in settings["search.exclude"]
    for folder in (".venv", ".tox", "build", "dist", ".terraform"):
        assert settings["search.exclude"][f"**/{folder}"]
    tasks = yaml.safe_load(_text(destination, "Taskfile.yml"))["tasks"]
    entrypoints = ["setup", "verify", "ci"]
    if service == "api":
        entrypoints.extend(["local:setup", "check", "test", "start"])
        project = tomllib.loads(_text(destination, "pyproject.toml"))
        assert not any(
            "pytest-xdist" in item for item in project["dependency-groups"]["dev"]
        )
        assert "--numprocesses" not in _text(destination, "Taskfile.yml")
        assert "--maxprocesses" not in _text(destination, "pytest.ini")
    for name in entrypoints:
        assert tasks[name]["cmds"][0] == {"task": "workspace:check"}
    assert tasks["workspace:check"]["internal"]
    assert tasks["workspace:check"]["run"] == "once"
    assert tasks["workspace:check"]["cmds"] == [
        (
            'uv run --no-project --no-python-downloads --offline --python ">=3.13" '
            "python scripts/check_workspace.py"
        )
    ]


@pytest.mark.parametrize(
    "variable", ["OneDrive", "OneDriveCommercial", "OneDriveConsumer"]
)
def test_generated_workspace_warning_detects_only_descendants(
    foundation: Path, tmp_path: Path, variable: str
) -> None:
    namespace = runpy.run_path(str(foundation / "scripts/check_workspace.py"))
    warning = namespace["sync_root_warning"]
    assert callable(warning)
    synced = tmp_path / "synced"
    assert warning(synced / "projects" / "app", env={variable: str(synced)})
    assert warning(synced, env={variable: str(synced)})
    assert warning(tmp_path / "synced-other", env={variable: str(synced)}) is None
    assert warning(tmp_path, env={variable: ""}) is None
    assert warning(tmp_path, env={}) is None


def test_generated_workspace_preflight_uses_uv_without_python_on_path(
    foundation: Path, tmp_path: Path
) -> None:
    uv = shutil.which("uv")
    assert uv is not None
    tasks = yaml.safe_load(_text(foundation, "Taskfile.yml"))["tasks"]
    (_, *arguments) = shlex.split(tasks["workspace:check"]["cmds"][0])
    environment = {
        **os.environ,
        "OneDrive": str(foundation.parent),
        "PATH": "",
        # An interpreter available to uv, not a bootstrapped consumer environment.
        "VIRTUAL_ENV": sys.prefix,
        "UV_CACHE_DIR": str(tmp_path / "uv-cache"),
        "UV_NO_CONFIG": "1",
    }
    assert shutil.which("python", path=environment["PATH"]) is None
    assert not (foundation / ".venv").exists()
    before = {
        path: path.read_bytes() for path in foundation.rglob("*") if path.is_file()
    }
    result = subprocess.run(  # noqa: S603 - resolved uv runs the generated offline preflight
        [uv, *arguments],
        cwd=foundation,
        env=environment,
        capture_output=True,
        text=True,
        check=False,
        timeout=_TIMEOUT_SECONDS,
    )
    assert result.returncode == 0, result.stderr
    assert "OneDrive" in result.stderr
    assert "non-synced" in result.stderr
    assert result.stdout == ""
    after = {
        path: path.read_bytes() for path in foundation.rglob("*") if path.is_file()
    }
    assert after == before


def test_api_test_task_passes_selectors(scaffold: Path) -> None:
    task = shutil.which("task")
    if task is None:
        pytest.skip("Task is required to verify generated selector forwarding.")
    result = _run(
        [task, "--dry", "test", "--", "tests/test_health.py", "-k", "live"],
        scaffold,
    )
    assert result.returncode == 0, result.stderr
    output = result.stdout + result.stderr
    assert "pytest tests/test_health.py -k live" in output
    assert "pytest tests tests/test_health.py" not in output


def test_api_lints_the_exported_openapi_file_with_redocly(scaffold: Path) -> None:
    config = yaml.safe_load(_text(scaffold, "redocly.yaml"))
    assert config["apis"]["app@v1"]["root"] == "./openapi.json"
    assert config["telemetry"] == "off"
    task = shutil.which("task")
    if task is None:
        pytest.skip("Task is required to verify the generated lint command.")
    result = _run([task, "--dry", "api:lint"], scaffold)
    assert result.returncode == 0, result.stderr
    output = result.stdout + result.stderr
    assert f"from {_MODULE}.main import app" in output
    assert "pathlib.Path('openapi.json').write_text(" in output
    assert "> openapi.json" not in output
    assert re.search(r"redocly/cli:\d+\.\d+\.\d+@sha256:[0-9a-f]{64} lint", output)


def test_api_settings_map_every_runtime_field_to_one_documented_variable(
    scaffold: Path,
) -> None:
    module = ast.parse(_text(scaffold, "src/app/settings.py"))
    settings = next(
        node
        for node in module.body
        if isinstance(node, ast.ClassDef) and node.name == "Settings"
    )
    declared = {
        statement.target.id: ast.unparse(statement.value)
        for statement in settings.body
        if isinstance(statement, ast.AnnAssign)
        and isinstance(statement.target, ast.Name)
        and statement.value is not None
    }
    runtime = [field.name for field in fields(RuntimeConfig)]
    assert list(declared) == runtime
    assert declared == {name: f"_RUNTIME_DEFAULTS.{name}" for name in runtime}
    assert f'env_prefix="{_ENV_PREFIX}"' in _text(scaffold, "src/app/settings.py")
    documented = [
        line.removeprefix("# ").partition("=")[0]
        for line in _text(scaffold, ".env.example").splitlines()
        if line.startswith(f"# {_ENV_PREFIX}")
    ]
    assert documented == [f"{_ENV_PREFIX}{name.upper()}" for name in runtime]
    readme = _text(scaffold, "README.md")
    configuration = readme.partition("### Configuration\n")[2].partition("\n### ")[0]
    runtime_project = tomllib.loads(_text(_ROOT, "packages/runtime/pyproject.toml"))
    extras = runtime_project["project"]["optional-dependencies"]
    assert extras
    assert all(f"`{extra}`" in configuration for extra in extras)
    for phrase in [".env.example", "platform-kit-runtime[<extra>]", "then `.env`"]:
        assert phrase in configuration


def test_api_project_pins_the_runtime_release_and_reviewed_tools(
    scaffold: Path,
) -> None:
    project = tomllib.loads(_text(scaffold, "pyproject.toml"))
    runtime = tomllib.loads(_text(_ROOT, "packages/runtime/pyproject.toml"))
    repository = tomllib.loads(_text(_ROOT, "pyproject.toml"))
    assert project["project"]["dependencies"][0] == (
        f"platform-kit-runtime>={runtime['project']['version']},<0.2"
    )
    assert [
        requirement.partition(">=")[0]
        for requirement in project["project"]["dependencies"]
    ] == ["platform-kit-runtime", "pydantic-settings", "uvicorn"]
    assert project["tool"]["uv"]["sources"]["platform-kit-runtime"] == {
        "git": "https://github.com/lfr-ai/agent-kit",
        "subdirectory": "packages/runtime",
        "rev": _COMMIT,
    }
    assert "package" not in project["tool"]["uv"]
    assert project["build-system"]["build-backend"] == "uv_build"
    assert project["tool"]["uv"]["build-backend"] == {"module-name": _MODULE}
    assert _MODULE not in sys.stdlib_module_names
    assert _MODULE not in packages_distributions()
    reviewed = set(repository["dependency-groups"]["dev"])
    development = set(project["dependency-groups"]["dev"])
    assert f"apm-cli=={APM_VERSION}" in development
    assert {"go-task-bin", "httpx", "pytest", "ruff"} <= {
        requirement.partition("==")[0] for requirement in development
    }
    assert development <= reviewed
    assert _PINS["scan"](scaffold) == []


def test_api_dockerfile_is_locked_multistage_and_non_root(scaffold: Path) -> None:
    dockerfile = _text(scaffold, "Dockerfile")
    instructions = [
        line.split(maxsplit=1)
        for line in dockerfile.splitlines()
        if line and not line.startswith((" ", "#"))
    ]
    bases = [rest.split()[0] for keyword, rest in instructions if keyword == "FROM"]
    assert len(bases) == _STAGES
    assert all(_DIGEST.search(base) for base in bases)
    runtime_stage = dockerfile.rpartition("\nFROM ")[2]
    # One numeric identity definition feeds both the account and the USER switch.
    assert "ARG APP_UID=10001\nARG APP_GID=10001\n" in runtime_stage
    assert '--gid "${APP_GID}"' in runtime_stage
    assert '--uid "${APP_UID}"' in runtime_stage
    assert "USER ${APP_UID}:${APP_GID}" in runtime_stage
    assert dockerfile.count("10001") == 2
    assert "EXPOSE 8080" in runtime_stage
    assert "COPY --from=builder /app/.venv /app/.venv" in runtime_stage
    assert '"app.main:app"' in runtime_stage
    assert '"--port", "8080"' in runtime_stage
    assert "uv sync --locked --no-dev --no-install-project" in dockerfile
    assert "uv sync --locked --no-dev --no-editable" in dockerfile
    assert "ADD " not in dockerfile
    patterns = [
        line
        for line in _text(scaffold, ".dockerignore").splitlines()
        if line and not line.startswith("#")
    ]
    assert patterns == [
        "*",
        "!pyproject.toml",
        "!uv.lock",
        "!src/",
        "**/.*",
        "**/__pycache__",
        "**/*.py[co]",
    ]
    hadolint = shutil.which("hadolint")
    if hadolint is None:
        return
    result = _run([hadolint, "--no-color", "Dockerfile"], scaffold)
    assert result.returncode == 0, result.stdout + result.stderr


def test_api_compose_base_is_hardened_and_unexposed(scaffold: Path) -> None:
    text = _text(scaffold, "compose.yaml")
    services = yaml.safe_load(text)["services"]
    assert isinstance(services, dict)
    assert set(services) == {"app"}
    app = services["app"]
    assert "profiles" not in app
    # The image's USER instruction owns the non-root identity.
    assert "user" not in app
    assert app["read_only"] is True
    assert app["cap_drop"] == ["ALL"]
    assert app["security_opt"] == ["no-new-privileges:true"]
    assert app["init"] is True
    assert "/health/live" in app["healthcheck"]["test"][-1]
    assert set(app["deploy"]["resources"]["limits"]) == {"cpus", "memory"}
    # Host exposure and the local .env belong to the development override.
    for service in services.values():
        assert "ports" not in service
        assert "env_file" not in service
    assert "azure" not in text.lower()


def test_api_compose_override_only_adds_local_access(scaffold: Path) -> None:
    base = yaml.safe_load(_text(scaffold, "compose.yaml"))["services"]
    override = yaml.safe_load(_text(scaffold, "compose.override.yaml"))
    assert set(override) == {"services"}
    services = override["services"]
    assert set(services) <= set(base)
    assert services["app"]["env_file"] == [{"path": ".env", "required": False}]
    # Compose Watch rebuilds from exactly the inputs the image build copies.
    watch = services["app"]["develop"]["watch"]
    copied = {
        source.rstrip("/")
        for line in _text(scaffold, "Dockerfile").splitlines()
        if line.startswith("COPY ") and "--from=" not in line
        for source in line.split()[1:-1]
        if not source.startswith("--")
    }
    assert {rule["action"] for rule in watch} == {"rebuild"}
    assert copied == {"src", "pyproject.toml", "uv.lock"}
    assert {rule["path"] for rule in watch} == copied
    assert set(services["app"]) <= {"env_file", "ports", "develop"}
    for service in services.values():
        assert all(port.startswith("127.0.0.1:") for port in service["ports"])


@pytest.mark.parametrize("env_file", ["", "APP_TRACING=true\n"])
def test_api_compose_is_valid_for_docker(
    docker_compose: str, scaffold: Path, tmp_path: Path, env_file: str
) -> None:
    project = tmp_path / "project"
    shutil.copytree(scaffold, project)
    if env_file:
        (project / ".env").write_text(env_file, encoding="utf-8")
    result = _run(
        [
            docker_compose,
            "compose",
            "--profile",
            "redis",
            "--profile",
            "postgres",
            "config",
            "--format",
            "json",
        ],
        project,
    )
    assert result.returncode == 0, result.stderr
    app = json.loads(result.stdout)["services"]["app"]
    assert app.get("environment", {}) == ({"APP_TRACING": "true"} if env_file else {})
    assert app["ports"][0]["host_ip"] == "127.0.0.1"


def test_api_compose_base_alone_publishes_no_ports(
    docker_compose: str, scaffold: Path, tmp_path: Path
) -> None:
    project = tmp_path / "project"
    shutil.copytree(scaffold, project)
    (project / ".env").write_text("APP_TRACING=true\n", encoding="utf-8")
    result = _run(
        [docker_compose, "compose", "-f", "compose.yaml", "config", "--format", "json"],
        project,
    )
    assert result.returncode == 0, result.stderr
    app = json.loads(result.stdout)["services"]["app"]
    assert "ports" not in app
    assert "environment" not in app


def test_api_ci_calls_the_reusable_check_with_catalog_inputs(scaffold: Path) -> None:
    workflow = yaml.safe_load(_text(scaffold, ".github/workflows/ci.yml"))
    catalog = json.loads(_text(_ROOT, "packages/delivery/catalog.json"))
    contract = catalog["github"]["delivery-python-ci"]
    assert workflow["permissions"] == {}
    jobs = workflow["jobs"]
    assert isinstance(jobs, dict)
    assert list(jobs) == ["check"]
    job = jobs["check"]
    assert job["uses"] == f"{_KIT_CI}@{_COMMIT}"
    assert job["permissions"] == contract["permissions"]
    supplied = job["with"]
    assert set(supplied) <= set(contract["inputs"])
    required = {name for name, item in contract["inputs"].items() if item["required"]}
    assert required <= set(supplied)
    taskfile = yaml.safe_load(_text(scaffold, "Taskfile.yml"))
    assert supplied["task"] in taskfile["tasks"]


def test_api_image_workflow_is_pinned_least_privilege_and_attested(
    scaffold: Path,
) -> None:
    workflows = scaffold / ".github/workflows"
    assert {path.name for path in workflows.iterdir()} == {
        "ci.yml",
        "dependabot-auto-merge.yml",
        "image.yml",
    }
    workflow = yaml.safe_load(_text(scaffold, ".github/workflows/image.yml"))
    assert workflow["permissions"] == {}
    triggers = workflow[True]
    assert isinstance(triggers, dict)
    assert "pull_request_target" not in triggers
    assert "image" in triggers["workflow_call"]["outputs"]
    job = workflow["jobs"]["image"]
    assert job["permissions"] == {
        "contents": "read",
        "packages": "write",
        "id-token": "write",
        "attestations": "write",
    }
    steps = job["steps"]
    for step in steps:
        assert "uses" in step or "${{" not in step["run"]
        if "uses" in step:
            assert _SHA_PINNED.match(step["uses"]), step["uses"]
    by_action = {
        step["uses"].partition("@")[0]: step for step in steps if "uses" in step
    }
    assert by_action["actions/checkout"]["with"]["persist-credentials"] is False
    build = by_action["docker/build-push-action"]["with"]
    assert build["push"] is True
    assert build["provenance"] == "mode=max"
    assert build["sbom"] is True
    attest = by_action["actions/attest"]["with"]
    assert attest["subject-digest"] == "${{ steps.build.outputs.digest }}"
    assert attest["push-to-registry"] is True


def test_api_generated_project_passes_its_own_checks_offline(
    scaffold: Path, tmp_path: Path
) -> None:
    project = tmp_path / "project"
    shutil.copytree(scaffold, project)
    for installed in [".agents", ".claude", ".github", "apm_modules"]:
        probe = project / installed / "skills/probe/test_probe.py"
        probe.parent.mkdir(parents=True, exist_ok=True)
        probe.write_text(_UNCHECKED, encoding="utf-8")
    taskfile = _text(project, "Taskfile.yml")
    for command in [
        "ruff format --check src tests scripts",
        "ruff check src tests scripts",
    ]:
        assert f"uv run --locked --no-sync {command}\n" in taskfile
    assert "      - uv run --locked --no-sync pytest {{.CLI_ARGS}}\n" in taskfile
    assert yaml.safe_load(taskfile)["tasks"]["check"]["cmds"] == [
        {"task": "workspace:check"},
        "uv run --locked --no-sync ruff check --fix src tests scripts",
        "uv run --locked --no-sync ruff format src tests scripts",
        {"task": "typecheck"},
        (
            'uv run --locked --no-sync pytest -m "not integration and not slow" '
            "{{.CLI_ARGS}}"
        ),
    ]
    # Ruff and pytest discover the project's own dedicated configuration files;
    # bare Ruff runs prove installed capabilities stay excluded.
    for arguments in [
        ["-m", "ruff", "format", "--check", "--no-cache", "src", "tests", "scripts"],
        ["-m", "ruff", "check", "--no-cache", "src", "tests", "scripts"],
        ["-m", "ruff", "format", "--check", "--no-cache"],
        ["-m", "ruff", "check", "--no-cache"],
        ["-m", "pytest", "-q", "-p", "no:cacheprovider", "-W", "error"],
    ]:
        result = _run([sys.executable, *arguments], project)
        assert result.returncode == 0, result.stdout + result.stderr
        assert "No Python files found" not in result.stdout + result.stderr
    task = shutil.which("task")
    if task is None:
        return
    result = _run([task, "--dry", "ci"], scaffold)
    assert result.returncode == 0, result.stderr
    output = result.stdout + result.stderr
    assert "ruff check" in output
    assert "pytest" in output


@pytest.mark.parametrize(
    ("data", "message"),
    [
        ({"kind": "library", "service": "api"}, "api scaffold requires a backend"),
        ({"kind": "frontend", "service": "api"}, "api scaffold requires a backend"),
        ({"service": "web"}, "Invalid choice"),
    ],
)
def test_api_service_rejects_unsupported_answers(
    renders: Renders, data: dict[str, object], message: str
) -> None:
    with pytest.raises(ValueError, match=message):
        renders.shared(data)
