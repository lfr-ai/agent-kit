"""Offline contracts for the Django variant of the starter api scaffold."""

import ast
from importlib.util import find_spec
import json
import os
from pathlib import Path
import runpy
import subprocess
import sys
from textwrap import dedent
import tomllib

import pytest
from scripts.checks.conventions import CHECKER
from tests.integration.starter.rendering import Renders
import yaml

_COMMIT = "1234567890abcdef1234567890abcdef12345678"  # pragma: allowlist secret - synthetic commit SHA
_ROOT = Path(__file__).resolve().parents[3]
_PINS = runpy.run_path(
    str(_ROOT / "packages/shared/.apm/skills/kit-verify-change/assets/check_pins.py")
)
_DJANGO_CHECKER = (
    _ROOT
    / "packages/backend/.apm/skills/kit-django-service/assets/check_django_settings.py"
)
_TIMEOUT_SECONDS = 180
_DJANGO = {"service": "api", "framework": "django", "kit_commit": _COMMIT}
_SOURCES = {
    "manage.py",
    "src/app/__init__.py",
    "src/app/apps.py",
    "src/app/environment.py",
    "src/app/errors.py",
    "src/app/exceptions.py",
    "src/app/health.py",
    "src/app/logging.py",
    "src/app/middleware.py",
    "src/app/problems.py",
    "src/app/settings.py",
    "src/app/urls.py",
    "src/app/wsgi.py",
    "tests/settings.py",
    "tests/test_checks.py",
    "tests/test_environment.py",
    "tests/test_health.py",
}
_FASTAPI_ONLY = {
    "redocly.yaml",
    "src/app/main.py",
    "src/app/logging.py",
    "tests/conftest.py",
    "tests/test_settings.py",
}
_ALLOWED_HOSTS = '[".azurecontainerapps.io"]'
_DEPLOYMENT = {
    "APP_ENVIRONMENT": "prod",
    "APP_ALLOWED_HOSTS": '["service.example.test"]',
}
_POSTGRES = {
    "APP_POSTGRES_HOST": "database.example.test",
    "APP_POSTGRES_DATABASE": "synthetic_database",
    "APP_POSTGRES_USER": "synthetic_user",
    "APP_POSTGRES_PASSWORD": "synthetic-database-password",
    "APP_POSTGRES_REQUIRE_TLS": "true",
}
_HOSTILE = {
    "APP_ENVIRONMENT": "not-a-stage",
    "APP_ALLOWED_HOSTS": '["*"]',
    "APP_SECRET_KEY": "synthetic-weak-key",
    "APP_POSTGRES_HOST": "",
    "APP_POSTGRES_PORT": "not-a-port",
    "APP_POSTGRES_ENTRA_AUTHENTICATION": "true",
    "APP_POSTGRES_MANAGED_IDENTITY_CLIENT_ID": "not-a-uuid",
}


def _files(root: Path) -> set[str]:
    return {
        path.relative_to(root).as_posix() for path in root.rglob("*") if path.is_file()
    }


def _text(root: Path, relative: str) -> str:
    return (root / relative).read_text(encoding="utf-8")


def _setting(project: Path, name: str) -> object:
    """Return the literal value of one annotated setting in ``app.settings``."""
    tree = ast.parse(_text(project, "src/app/settings.py"))
    [value] = [
        node.value
        for node in tree.body
        if isinstance(node, ast.AnnAssign)
        and isinstance(node.target, ast.Name)
        and node.target.id == name
        and node.value is not None
    ]
    return ast.literal_eval(value)


def _process(
    project: Path,
    arguments: list[str],
    *,
    extra_environment: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    environment = {
        **{
            key: value
            for key, value in os.environ.items()
            if not key.startswith(
                (
                    "APP_",
                    "DJANGO_",
                    "PYTEST_",
                    "OTEL_",
                    "AZURE_",
                    "APPLICATIONINSIGHTS_",
                )
            )
        },
        "PYTHONPATH": "src",
        "PYTHONDONTWRITEBYTECODE": "1",
        "PYTEST_DEBUG_TEMPROOT": str(project),
        **(extra_environment or {}),
    }
    return subprocess.run(  # noqa: S603 - fixed offline tool invocations
        [sys.executable, *arguments],
        cwd=project,
        env=environment,
        capture_output=True,
        text=True,
        check=False,
        timeout=_TIMEOUT_SECONDS,
    )


def _run(
    project: Path,
    arguments: list[str],
    *,
    extra_environment: dict[str, str] | None = None,
) -> None:
    result = _process(project, arguments, extra_environment=extra_environment)
    assert result.returncode == 0, result.stdout + result.stderr


def _require_django() -> None:
    missing = [name for name in ("django", "pytest_django") if find_spec(name) is None]
    assert not missing, (
        f"Required Django behavior proof unavailable: {', '.join(missing)}. "
        "Provision the reviewed root environment, then rerun; this must not skip."
    )


@pytest.fixture(scope="module")
def django(renders: Renders) -> Path:
    return renders.shared(_DJANGO)


def test_framework_defaults_to_fastapi_and_django_swaps_only_app_modules(
    renders: Renders, django: Path
) -> None:
    fastapi = renders.shared({"service": "api", "kit_commit": _COMMIT})
    assert yaml.safe_load(_text(fastapi, ".copier-answers.yml"))["framework"] == (
        "fastapi"
    )
    assert yaml.safe_load(_text(django, ".copier-answers.yml"))["framework"] == (
        "django"
    )
    shared = _files(fastapi) - _FASTAPI_ONLY - {"src/app/settings.py"}
    assert _files(django) == shared | _SOURCES
    assert "framework" not in yaml.safe_load(
        _text(renders.shared({"kind": "backend"}), ".copier-answers.yml")
    )


@pytest.mark.parametrize(
    ("answers", "message"),
    [
        ({"cache": "redis"}, "Redis rate limiter is part of the FastAPI runtime"),
        ({"auth": "entra-bearer"}, "Entra bearer validation is part of the FastAPI"),
        ({"ai_service": "text"}, "text generator is part of the FastAPI runtime"),
        ({"framework": "flask"}, "Invalid choice"),
    ],
)
def test_django_rejects_fastapi_runtime_features(
    renders: Renders, answers: dict[str, str], message: str
) -> None:
    with pytest.raises(ValueError, match=message):
        renders.shared({**_DJANGO, **answers})


def test_django_rejects_a_framework_without_the_api_scaffold(
    renders: Renders,
) -> None:
    with pytest.raises(ValueError, match="framework=django requires service=api"):
        renders.shared({"kind": "backend", "framework": "django"})


def test_django_project_declares_only_its_own_runtime(django: Path) -> None:
    project = tomllib.loads(_text(django, "pyproject.toml"))
    names = [
        requirement.partition(">=")[0].partition("[")[0]
        for requirement in project["project"]["dependencies"]
    ]
    assert names == ["django", "gunicorn", "pydantic-settings"]
    assert "sources" not in project["tool"]["uv"]
    development = {
        requirement.partition("==")[0]
        for requirement in project["dependency-groups"]["dev"]
    }
    assert {"pytest", "pytest-django", "ruff"} <= development
    assert "httpx" not in development
    pytest_config = _text(django, "pytest.ini")
    assert "DJANGO_SETTINGS_MODULE = tests.settings" in pytest_config


def test_django_request_context_then_health_lead_the_middleware(django: Path) -> None:
    middleware = _setting(django, "MIDDLEWARE")
    assert isinstance(middleware, list)
    assert middleware[:3] == [
        "app.middleware.RequestContextMiddleware",
        "app.health.HealthMiddleware",
        "django.middleware.security.SecurityMiddleware",
    ]


def test_django_logging_drops_client_input_from_security_records(
    django: Path,
) -> None:
    logging = _setting(django, "LOGGING")
    assert isinstance(logging, dict)
    loggers = logging["loggers"]
    assert loggers["django.security"] == {"level": "CRITICAL"}
    # app.problems logs each error response once; django.request would repeat it.
    assert loggers["django.request"] == {"level": "CRITICAL"}


def test_django_image_serves_wsgi_with_gunicorn(django: Path) -> None:
    runtime_stage = _text(django, "Dockerfile").rpartition("\nFROM ")[2]
    assert "ENV DJANGO_SETTINGS_MODULE=app.settings" in runtime_stage
    assert '"gunicorn", "app.wsgi"' in runtime_stage
    assert '"0.0.0.0:8080"' in runtime_stage
    # The read-only root filesystem has no room for gunicorn's control socket.
    assert '"--no-control-socket"' in runtime_stage
    assert "uvicorn" not in runtime_stage


def test_django_debug_launch_matches_the_start_task(django: Path) -> None:
    (launch,) = json.loads(_text(django, ".vscode/launch.json"))["configurations"]
    assert launch["django"] is True
    assert launch["program"] == "${workspaceFolder}/manage.py"
    start = yaml.safe_load(_text(django, "Taskfile.yml"))["tasks"]["start"]
    command = start["cmds"][-1]
    for name, value in start.get("vars", {}).items():
        command = command.replace(f"{{{{.{name}}}}}", str(value))
    assert f"manage.py {' '.join(launch['args'])}" in command


def test_django_migrations_are_an_explicit_task_only_with_a_database(
    renders: Renders, django: Path
) -> None:
    assert "migrate" not in yaml.safe_load(_text(django, "Taskfile.yml"))["tasks"]
    database = renders.shared({**_DJANGO, "data": "postgresql"})
    tasks = yaml.safe_load(_text(database, "Taskfile.yml"))["tasks"]
    assert "manage.py migrate" in str(tasks["migrate"]["cmds"])
    assert (database / "src/app/postgresql/base.py").is_file()


@pytest.mark.parametrize(
    ("iac", "path", "default"),
    [
        ("bicep", "infra/main.bicep", f"APP_ALLOWED_HOSTS: '{_ALLOWED_HOSTS}'"),
        (
            "terraform",
            "infra/main.tf",
            f"APP_ALLOWED_HOSTS = jsonencode({json.loads(_ALLOWED_HOSTS)!r}",
        ),
    ],
)
def test_django_deployments_default_allowed_hosts_to_container_apps(
    renders: Renders, iac: str, path: str, default: str
) -> None:
    project = renders.shared({**_DJANGO, "iac": iac})
    assert default.replace("'", '"') in _text(project, path).replace("'", '"')
    assert f"APP_ALLOWED_HOSTS={_ALLOWED_HOSTS}" in _text(project, ".env.prod.example")


@pytest.mark.parametrize(
    "answers",
    [
        {},
        {"data": "postgresql"},
        {
            "data": "postgresql",
            "iac": "bicep",
            "telemetry": "application-insights",
        },
        {"iac": "terraform", "telemetry": "application-insights"},
    ],
    ids=["minimal", "postgresql", "full-bicep", "telemetry-terraform"],
)
def test_django_service_passes_its_own_checks_offline(
    renders: Renders, tmp_path: Path, answers: dict[str, str]
) -> None:
    project = renders.copy({**_DJANGO, **answers}, tmp_path / "app")
    assert _PINS["scan"](project) == []
    code = ["manage.py", "src", "scripts"]
    for arguments in (
        ["-m", "ruff", "format", "--check", "--no-cache", *code, "tests"],
        ["-m", "ruff", "check", "--no-cache", *code, "tests"],
        [str(CHECKER), "--magic-numbers", "--docstrings", *code],
        [str(_DJANGO_CHECKER), "manage.py", "src"],
    ):
        _run(project, arguments)


@pytest.mark.parametrize("contamination", ["clean", "environment", "dotenv"])
def test_django_generated_tests_pass(
    renders: Renders, tmp_path: Path, contamination: str
) -> None:
    _require_django()
    project = renders.copy(_DJANGO, tmp_path / "app")
    if contamination == "dotenv":
        (project / ".env").write_text(
            "".join(f"{name}='{value}'\n" for name, value in _HOSTILE.items()),
            encoding="utf-8",
        )
    # Inject *after* the harness scrub: the generated suite must isolate itself.
    _run(
        project,
        ["-m", "pytest", "-q", "-p", "no:cacheprovider", "tests"],
        extra_environment=_HOSTILE if contamination == "environment" else {},
    )


@pytest.mark.parametrize(
    ("variable", "valid", "invalid"),
    [
        ("APP_POSTGRES_PORT", "1", "0"),
        ("APP_POSTGRES_PORT", "65535", "65536"),
        ("APP_POSTGRES_PORT", "5432", "synthetic-invalid-port"),
        ("APP_POSTGRES_DATABASE", "synthetic_database", ""),
        ("APP_POSTGRES_USER", "synthetic_user", " \t"),
        ("APP_POSTGRES_HOST", "database.example.test", ""),
        ("APP_ALLOWED_HOSTS", '[".example.test"]', '["https://example.test"]'),
        ("APP_ALLOWED_HOSTS", '["service.example.test"]', '["example.test:443"]'),
        ("APP_ALLOWED_HOSTS", '["service.example.test"]', '[" "]'),
        ("APP_ALLOWED_HOSTS", '["testserver"]', '["testserver."]'),
        ("APP_ALLOWED_HOSTS", '[".example.test"]', '[".example.test."]'),
        ("APP_POSTGRES_REQUIRE_TLS", "true", "false"),
    ],
    ids=[
        "port-zero",
        "port-overflow",
        "port-not-an-integer",
        "blank-database",
        "whitespace-user",
        "blank-host",
        "host-is-url",
        "host-has-port",
        "blank-allowed-host",
        "host-trailing-dot",
        "host-suffix-trailing-dot",
        "deployed-password-without-tls",
    ],
)
@pytest.mark.parametrize("source", ["starter", "portable"])
def test_django_rejects_invalid_configuration_before_database_access(
    renders: Renders, variable: str, valid: str, invalid: str, source: str
) -> None:
    project = renders.shared({**_DJANGO, "data": "postgresql"})
    environment_path = (
        project / "src/app/environment.py"
        if source == "starter"
        else (
            _ROOT
            / "packages/backend/.apm/skills/kit-django-service"
            / "assets/environment.py.template"
        )
    )
    # This public loader needs pydantic-settings, not Django or a database driver.
    script = dedent("""
        import os
        import runpy
        import sys
        import traceback

        source, variable, valid, invalid = sys.argv[1:]
        module = runpy.run_path(source)
        ConfigurationError = module["ConfigurationError"]
        load_settings = module["load_settings"]
        os.environ[variable] = valid
        load_settings()  # Prove the neighboring valid configuration is accepted.
        os.environ[variable] = invalid
        try:
            load_settings()
        except ConfigurationError as error:
            assert error.fields == (variable,), (
                f"Expected only {variable}, got {error.fields}"
            )
            assert variable in str(error), "Name the setting the operator must correct"
            diagnostic = "".join(traceback.format_exception(error))
            assert "synthetic-database-password" not in diagnostic
            assert "synthetic-invalid-port" not in diagnostic
            assert error.__context__ is None, "Parser context must not leak values"
        else:
            raise AssertionError(f"{variable} accepted invalid value {invalid!r}")
    """)
    _run(
        project,
        ["-c", script, str(environment_path), variable, valid, invalid],
        extra_environment={**_DEPLOYMENT, **_POSTGRES},
    )


def test_django_postgresql_readiness_recovers_without_weakening_error_headers(
    renders: Renders, tmp_path: Path
) -> None:
    _require_django()
    project = renders.copy({**_DJANGO, "data": "postgresql"}, tmp_path / "app")
    script = dedent("""
        from contextlib import contextmanager
        from unittest.mock import patch
        from app.wsgi import application
        from django.conf import settings
        from django.db import OperationalError
        from django.test import Client

        assert settings.DATABASES["default"]["ENGINE"] == "django.db.backends.postgresql"

        class Database:
            unavailable = False

            @contextmanager
            def cursor(self):
                if self.unavailable:
                    raise OperationalError("synthetic-database-secret")
                yield self

            def execute(self, statement):
                assert statement == "SELECT 1", "Readiness must only probe availability"

        database = Database()
        client = Client(raise_request_exception=False)
        headers = {"host": "10.0.0.4:8080", "x-request-id": "offline-postgres"}
        # Replace the connection port, not Django or its request/middleware stack.
        # No PostgreSQL driver, server, DNS lookup or managed identity is involved.
        with patch("app.health.connections", {"default": database}):
            healthy = client.get("/health/ready", secure=True, headers=headers)
            assert healthy.status_code == 200
            assert healthy.json() == {"status": "ready"}
            database.unavailable = True
            failed = client.get("/health/ready", secure=True, headers=headers)
            assert client.get("/health/live", headers=headers).json() == {"status": "ok"}
            database.unavailable = False
            recovered = client.get("/health/ready", secure=True, headers=headers)
            assert recovered.status_code == 200
            assert recovered.json() == {"status": "ready"}

        assert failed.status_code == 503
        assert failed["Content-Type"] == "application/problem+json"
        problem = failed.json()
        assert problem.pop("instance").startswith("urn:uuid:")
        assert problem == {
            "type": "about:blank", "title": "Service Unavailable", "status": 503,
            "code": "service_unavailable",
        }
        assert failed["X-Request-ID"] == "offline-postgres"
        assert failed["Cache-Control"] == "no-store"
        assert b"synthetic-database-secret" not in failed.content
        assert failed.get("X-Content-Type-Options") == "nosniff", (
            "Readiness errors bypassed security response headers"
        )
        assert failed.get("X-Frame-Options") == "DENY"
        assert failed.get("Referrer-Policy") == "same-origin"
        assert "max-age=31536000" in failed.get("Strict-Transport-Security", "")
    """)
    _run(
        project,
        ["-c", script],
        extra_environment={
            **_DEPLOYMENT,
            **_POSTGRES,
            "DJANGO_SETTINGS_MODULE": "app.settings",
        },
    )
