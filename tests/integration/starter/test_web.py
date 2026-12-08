"""Offline contracts for the opt-in React single-page app scaffold in web/."""

from collections.abc import Mapping
from configparser import ConfigParser
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
from urllib.parse import urlsplit

from copier import run_copy
import pytest
from tests.integration.starter.rendering import Renders
import yaml

_COMMIT = "1234567890abcdef1234567890abcdef12345678"
_BUILD_FLAG = "AGENT_KIT_WEB_BUILD"
_BUILD_TIMEOUT_SECONDS = 600
_TASK_STARTUP_TIMEOUT_SECONDS = 300
_JINJA_MARKERS = ("{{", "{%", "{#")
_API_ORIGIN = "http://127.0.0.1:8080"
_SHELL = {
    "web/README.md",
    "web/biome.json",
    "web/bunfig.toml",
    "web/index.html",
    "web/package.json",
    "web/public/config.json",
    "web/src/app-shell.tsx",
    "web/src/main.tsx",
    "web/src/pages/errors.tsx",
    "web/src/pages/home.tsx",
    "web/src/router.tsx",
    "web/src/runtime-config.test.ts",
    "web/src/runtime-config.ts",
    "web/src/styles.css",
    "web/src/test/setup.ts",
    "web/src/theme-toggle.test.tsx",
    "web/src/theme-toggle.tsx",
    "web/src/vite-env.d.ts",
    "web/tsconfig.app.json",
    "web/tsconfig.json",
    "web/tsconfig.node.json",
    "web/vite.config.ts",
    "web/vitest.config.ts",
}
_IDENTITY_FILES = {
    "web/redirect.html",
    "web/src/auth/auth-fetch.test.ts",
    "web/src/auth/auth-fetch.ts",
    "web/src/auth/msal.ts",
    "web/src/auth/redirect-bridge.ts",
    "web/src/auth/user-menu.tsx",
}
_API_FILES = {"web/src/api.ts"}
_MSAL = {"@azure/msal-browser", "@azure/msal-react"}
_SCRIPTS = {
    "dev": "vite",
    "build": "tsc -b && vite build",
    "preview": "vite preview",
    "typecheck": "tsc -b",
    "test": "vitest run",
    "lint": "biome check .",
    "format": "biome check --write .",
    "check": "biome check . && tsc -b && vitest run",
}
_WEB_TASKS = {"web:install", "web:dev", "web:check", "web:build", "web:ci"}
_IGNORED = ("web/node_modules/", "web/dist/")
# Each case is (answers, identity, api).
_SELECTIONS = {
    "frontend": (
        {"kind": "frontend", "web": "react", "kit_commit": _COMMIT},
        False,
        False,
    ),
    "frontend-identity": (
        {
            "kind": "frontend",
            "web": "react",
            "identity": True,
            "kit_commit": _COMMIT,
        },
        True,
        False,
    ),
    "fullstack": (
        {"kind": "fullstack", "web": "react", "kit_commit": _COMMIT},
        False,
        False,
    ),
    "fullstack-api": (
        {"kind": "fullstack", "service": "api", "web": "react", "kit_commit": _COMMIT},
        False,
        True,
    ),
    "fullstack-api-identity": (
        {
            "kind": "fullstack",
            "service": "api",
            "web": "react",
            "identity": True,
            "kit_commit": _COMMIT,
        },
        True,
        True,
    ),
    "django-react": (
        {
            "kind": "fullstack",
            "service": "api",
            "framework": "django",
            "web": "react",
            "kit_commit": _COMMIT,
        },
        False,
        True,
    ),
    "django-react-identity": (
        {
            "kind": "fullstack",
            "service": "api",
            "framework": "django",
            "web": "react",
            "identity": True,
            "kit_commit": _COMMIT,
        },
        True,
        True,
    ),
}
_DEFAULTS = {
    "backend": ({}, False),
    "frontend": ({"kind": "frontend"}, True),
    "fullstack": ({"kind": "fullstack"}, True),
    "fullstack-api": (
        {"kind": "fullstack", "service": "api", "kit_commit": _COMMIT},
        True,
    ),
}
# Install, then every gate a developer runs before shipping the app.
_BUILD_STEPS = (
    ("install",),
    ("run", "lint"),
    ("run", "typecheck"),
    ("run", "test"),
    ("run", "build"),
)


def _files(root: Path) -> set[str]:
    return {
        path.relative_to(root).as_posix() for path in root.rglob("*") if path.is_file()
    }


def _text(root: Path, relative: str) -> str:
    return (root / relative).read_text(encoding="utf-8")


def _answers(root: Path) -> dict[str, object]:
    answers = yaml.safe_load(_text(root, ".copier-answers.yml"))
    assert isinstance(answers, dict)
    return answers


@pytest.mark.parametrize(
    ("answers", "identity", "api"), _SELECTIONS.values(), ids=_SELECTIONS
)
def test_web_renders_only_the_selected_app_shell(
    renders: Renders, answers: Mapping[str, object], identity: bool, api: bool
) -> None:
    project = renders.shared(answers)
    web = {name for name in _files(project) if name.startswith("web/")}
    expected = (
        _SHELL
        | (_IDENTITY_FILES if identity else set())
        | (_API_FILES if api else set())
    )
    assert web == expected
    for name in web:
        text = _text(project, name)
        assert not [marker for marker in _JINJA_MARKERS if marker in text], name
        assert text.endswith("\n"), name
    assert _answers(project)["web"] == "react"
    package = json.loads(_text(project, "web/package.json"))
    assert package["private"] is True
    assert package["type"] == "module"
    assert package["packageManager"].startswith("bun@")
    assert package["scripts"] == _SCRIPTS
    dependencies: dict[str, str] = package["dependencies"]
    versions = {**dependencies, **package["devDependencies"]}
    assert all(version[0].isdigit() for version in versions.values()), versions
    assert (dependencies.keys() >= _MSAL) is identity
    assert not _MSAL & package["devDependencies"].keys()


def test_web_and_python_share_a_line_width(renders: Renders) -> None:
    project = renders.shared(_SELECTIONS["frontend"][0])
    biome = json.loads(_text(project, "web/biome.json"))
    editor = ConfigParser()
    editor.read_string("[root]\n" + _text(project, ".editorconfig"))
    assert biome["formatter"]["lineWidth"] == 88
    assert editor["*.py"]["max_line_length"] == "88"
    assert editor["*.{js,jsx,ts,tsx,json,jsonc,css}"]["max_line_length"] == "88"
    assert editor["*.{md,yml,yaml}"]["max_line_length"] == "120"


@pytest.mark.parametrize(
    ("answers", "identity", "api"), _SELECTIONS.values(), ids=_SELECTIONS
)
def test_web_proxies_the_api_and_reads_public_runtime_config(
    renders: Renders, answers: Mapping[str, object], identity: bool, api: bool
) -> None:
    project = renders.shared(answers)
    vite = _text(project, "web/vite.config.ts")
    assert ("proxy" in vite) is api
    assert (_API_ORIGIN in vite) is api
    assert ("redirect.html" in vite) is identity
    home = _text(project, "web/src/pages/home.tsx")
    assert ('role="status"' in home) is api
    if api:
        assert '"/api"' in vite
        assert '"/health"' in vite
        assert "/health/ready" in _text(project, "web/src/api.ts")
    config = json.loads(_text(project, "web/public/config.json"))
    assert config["environment"] == "local"
    assert ("auth" in config) is identity
    if identity:
        authority = urlsplit(config["auth"]["authority"])
        assert (authority.scheme, authority.hostname) == (
            "https",
            "login.microsoftonline.com",
        )
        assert ("apiScope" in config["auth"]) is api
    shell = _text(project, "web/src/app-shell.tsx")
    for landmark in ("<header", "<nav", "<main", "<footer", 'className="skip-link"'):
        assert landmark in shell
    assert ("UserMenu" in shell) is identity
    assert "VITE_" not in _text(project, "web/src/runtime-config.ts")
    config_test = _text(project, "web/src/runtime-config.test.ts")
    assert ("VALID.auth" in config_test) is identity


@pytest.mark.parametrize(
    ("answers", "identity", "api"), _SELECTIONS.values(), ids=_SELECTIONS
)
def test_web_adds_tasks_ignores_and_documentation(
    renders: Renders, answers: Mapping[str, object], identity: bool, api: bool
) -> None:
    project = renders.shared(answers)
    tasks = yaml.safe_load(_text(project, "Taskfile.yml"))["tasks"]
    assert tasks.keys() >= _WEB_TASKS
    assert all(tasks[name]["dir"] == "web" for name in _WEB_TASKS)
    ignored = _text(project, ".gitignore").splitlines()
    assert all(entry in ignored for entry in _IGNORED)
    assert "web/README.md" in _text(project, "README.md")
    readme = _text(project, "web/README.md")
    assert ("Same-origin API" in readme) is api
    assert ("redirect.html" in readme) is identity


@pytest.mark.parametrize(
    ("answers", "identity", "api"), _SELECTIONS.values(), ids=_SELECTIONS
)
def test_selected_web_participates_in_completion_gates(
    renders: Renders, answers: Mapping[str, object], identity: bool, api: bool
) -> None:
    project = renders.shared(answers)
    tasks = yaml.safe_load(_text(project, "Taskfile.yml"))["tasks"]
    assert tasks["verify"]["cmds"] == [
        {"task": "verify:python"},
        {"task": "web:check"},
    ]
    assert tasks["ci"]["cmds"] == [{"task": "ci:python"}, {"task": "web:ci"}]
    assert tasks["ci:python"]["cmds"][-2:] == [
        {"task": "verify:python"},
        {"task": "duplication"},
    ]
    assert "bun" not in str(tasks["verify:python"])
    assert "web:" not in str(tasks["ci:python"])
    assert tasks["web:ci"]["dir"] == "web"
    assert tasks["web:ci"]["cmds"] == [
        {"task": "workspace:check"},
        "bun install --frozen-lockfile",
        {"task": "web:check"},
    ]
    assert tasks["web:check"]["cmds"][-1] == "bun run check"
    if api:
        assert tasks["check"]["cmds"][-1] == {"task": "web:check"}
    readme = _text(project, "web/README.md")
    for text in ("task verify", "task ci", "web/bun.lock", "not generated"):
        assert text in readme
    assert "SPA hosting" in readme
    assert "index.html" in readme
    if answers.get("framework") == "django":
        assert "Django Entra bearer validation is not generated" in readme
    assert ("MSAL" in readme) is identity


@pytest.mark.parametrize(
    ("answers", "api"),
    [(answers, api) for answers, _, api in _SELECTIONS.values()],
    ids=_SELECTIONS,
)
def test_selected_web_dependabot_updates_the_web_lock(
    renders: Renders, answers: Mapping[str, object], api: bool
) -> None:
    project = renders.shared(answers)
    config = yaml.safe_load(_text(project, ".github/dependabot.yml"))
    updates = {item["package-ecosystem"]: item for item in config["updates"]}
    assert set(updates) == {"github-actions", "uv", "bun"} | (
        {"docker"} if api else set()
    )
    bun = updates["bun"]
    assert bun["directory"] == "/web"
    assert bun["cooldown"]["default-days"] == updates["uv"]["cooldown"]["default-days"]
    assert set(bun["groups"]) == {"web-security", "web-dependencies"}
    automerge = _text(project, ".github/workflows/dependabot-auto-merge.yml")
    assert "startsWith(github.head_ref, 'dependabot/bun/')" in automerge
    assert "Web check / bun run check" in automerge


@pytest.mark.parametrize("framework", ["fastapi", "django"])
def test_selected_web_task_dry_run_checks_without_installing(
    renders: Renders, framework: str
) -> None:
    executable = shutil.which("task")
    if executable is None:
        pytest.skip("Task is unavailable")
    project = renders.shared(
        {
            "kind": "fullstack",
            "service": "api",
            "framework": framework,
            "web": "react",
            "kit_commit": _COMMIT,
        }
    )
    result = subprocess.run(  # noqa: S603 - installed Task in dry-run mode; no commands execute
        [executable, "--dry", "ci", "verify", "check"],
        cwd=project,
        capture_output=True,
        text=True,
        check=False,
        timeout=_TASK_STARTUP_TIMEOUT_SECONDS,
    )
    assert result.returncode == 0, result.stderr
    output = result.stdout + result.stderr
    assert "bun install --frozen-lockfile" in output
    assert "bun run check" in output
    assert "uv run --locked --no-sync pytest" in output
    assert not (project / "web/bun.lock").exists()
    assert not (project / "web/node_modules").exists()


@pytest.mark.parametrize("kind", ["backend", "library"])
def test_web_requires_a_frontend_or_fullstack_project(
    renders: Renders, kind: str
) -> None:
    with pytest.raises(ValueError, match="requires a frontend or fullstack project"):
        renders.shared({"kind": kind, "web": "react"})


@pytest.mark.parametrize(("answers", "asked"), _DEFAULTS.values(), ids=_DEFAULTS)
def test_web_defaults_to_no_app(
    renders: Renders, answers: Mapping[str, object], asked: bool
) -> None:
    project = renders.shared(answers)
    assert not (project / "web").exists()
    assert _answers(project).get("web") == ("none" if asked else None)
    assert "web:" not in _text(project, "Taskfile.yml")
    assert "web/" not in _text(project, ".gitignore")
    assert "web/" not in _text(project, "README.md")


@pytest.mark.slow
def test_rendered_web_app_installs_checks_and_builds(template_source: Path) -> None:
    """Opt-in network build: installs packages from the registry with Bun."""
    bun = shutil.which("bun")
    if os.environ.get(_BUILD_FLAG) != "1":
        pytest.skip(f"Set {_BUILD_FLAG}=1 to install and build the rendered web app")
    if bun is None:
        pytest.skip("Bun is unavailable; no installation attempted")
    # The system temporary folder stays outside synced folders such as OneDrive.
    with tempfile.TemporaryDirectory(
        prefix="agent-kit-web-", dir=tempfile.gettempdir(), ignore_cleanup_errors=True
    ) as root:
        project = Path(root) / "app"
        run_copy(
            str(template_source),
            project,
            data=dict(_SELECTIONS["fullstack-api-identity"][0]),
            defaults=True,
            quiet=True,
        )
        for step in _BUILD_STEPS:
            result = subprocess.run(  # noqa: S603 - resolved Bun; fixed arguments
                [bun, *step],
                cwd=project / "web",
                capture_output=True,
                text=True,
                check=False,
                timeout=_BUILD_TIMEOUT_SECONDS,
            )
            assert result.returncode == 0, (step, result.stdout, result.stderr)
        assert (project / "web/dist/index.html").is_file()
        assert (project / "web/dist/redirect.html").is_file()
