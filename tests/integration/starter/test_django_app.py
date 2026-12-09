"""Native Django app, request and startup regressions in disposable Copier projects."""

from pathlib import Path
from textwrap import dedent

import pytest
from tests.integration.starter.rendering import Renders
from tests.integration.starter.test_django import (
    _DEPLOYMENT,
    _DJANGO,
    _process,
    _require_django,
    _run,
)

_KEY = "synthetic-signing-key-" + "0123456789abcdef" * 3
_SIGNING_CONFIGS = {
    "sessions": "django.contrib.sessions.apps.SessionsConfig",
    "auth": "django.contrib.auth.apps.AuthConfig",
    "messages": "django.contrib.messages.apps.MessagesConfig",
}
_ENVIRONMENT = {
    **_DEPLOYMENT,
    "APP_ALLOWED_HOSTS": '["testserver"]',
    "DJANGO_SETTINGS_MODULE": "tests.feature_settings",
}
_FEATURE = {
    "src/app/feature/__init__.py": "",
    "src/app/feature/apps.py": """
        from django.apps import AppConfig

        class FeatureConfig(AppConfig):
            name = "app.feature"
    """,
    "src/app/feature/models.py": """
        from django.db import models

        class Widget(models.Model):
            name = models.CharField(max_length=64, unique=True)
    """,
    "src/app/feature/migrations/__init__.py": "",
    "src/app/feature/migrations/0001_initial.py": """
        from django.db import migrations, models

        class Migration(migrations.Migration):
            initial = True
            dependencies = []
            operations = [
                migrations.CreateModel(
                    name="Widget",
                    fields=[
                        ("id", models.BigAutoField(
                            auto_created=True, primary_key=True,
                            serialize=False, verbose_name="ID",
                        )),
                        ("name", models.CharField(max_length=64, unique=True)),
                    ],
                ),
            ]
    """,
    "src/app/feature/views.py": """
        import logging
        from django.http import JsonResponse
        from django.views.decorators.csrf import csrf_exempt
        from django.views.decorators.http import require_safe
        from app.feature.models import Widget

        @csrf_exempt
        @require_safe
        def widgets(request):
            return JsonResponse({"names": list(
                Widget.objects.order_by("name").values_list("name", flat=True)
            )})

        def csrf_protected(request):
            return JsonResponse({"accepted": True})

        def explode(request):
            try:
                raise ValueError("synthetic-cause-secret")
            except ValueError as cause:
                raise RuntimeError("synthetic-exception-secret") from cause

        def diagnostic(request, mode):
            logger = logging.getLogger("app.feature")
            if mode == "message":
                logger.error("payload=%s", "synthetic-message-secret",
                             extra={"event": "application.log"})
            else:
                try:
                    explode(request)
                except RuntimeError:
                    logger.exception("payload=%s", "synthetic-message-secret",
                                     extra={"event": "application.log"})
            return JsonResponse({"accepted": True})
    """,
    "src/app/feature/urls.py": """
        from django.urls import path
        from app.urls import handler400, handler403, handler404, handler500
        from app.feature import views

        urlpatterns = [
            path("widgets", views.widgets),
            path("csrf", views.csrf_protected),
            path("explode", views.explode),
            path("diagnostic/<str:mode>", views.diagnostic),
        ]
    """,
    "tests/feature_settings.py": """
        from app.settings import *

        INSTALLED_APPS = [*INSTALLED_APPS, "app.feature.apps.FeatureConfig"]
        ROOT_URLCONF = "app.feature.urls"
        DATABASES = {"default": {
            "ENGINE": "django.db.backends.sqlite3", "NAME": ":memory:",
        }}
    """,
}
_REQUEST_TESTS = """
from django.core.management import call_command
from app.feature.models import Widget


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("method", "path", "host", "status", "code"),
    [
        ("POST", "/widgets", "testserver", 405, "method_not_allowed"),
        ("POST", "/csrf", "testserver", 403, "forbidden"),
        ("GET", "/missing", "attacker.test", 400, "bad_request"),
        ("GET", "/missing", "testserver", 404, "not_found"),
        ("GET", "/explode", "testserver", 500, "internal_error"),
    ],
    ids=["method", "csrf", "host", "missing", "exception"],
)
def test_native_feature_errors_keep_the_wire_contract(
    caplog, method, path, host, status, code,
):
    # pytest-django creates SQLite from our real migration, not a schema fake.
    call_command("check", fail_level="WARNING")
    call_command("makemigrations", "feature", check=True, dry_run=True)
    Widget.objects.create(name="synthetic-widget")
    client = Client(enforce_csrf_checks=True, raise_request_exception=False)
    success = client.get("/widgets", secure=True)
    assert success.status_code == 200
    assert success.json() == {"names": ["synthetic-widget"]}

    response = client.generic(
        method, path, secure=True, HTTP_HOST=host,
        HTTP_X_REQUEST_ID="native-error-request",
    )

    assert response.status_code == status
    assert response["X-Request-ID"] == "native-error-request"
    assert response["Content-Type"] == "application/problem+json", (
        f"Native {status} responses must not fall back to HTML"
    )
    body = response.json()
    # RFC 9457 member order; only the generic 500 carries a detail.
    assert list(body) == [
        "type", "title", "status", *(["detail"] if status == 500 else []),
        "instance", "code",
    ]
    assert (body["type"], body["status"], body["code"]) == ("about:blank", status, code)
    assert body["instance"].startswith("urn:uuid:")
    problems = [record for record in caplog.records if record.name == "app.problems"]
    assert [(vars(record)["http_status"], vars(record)["instance"]) for record in problems] == [
        (status, body["instance"])
    ], "Each problem response is logged exactly once"
    assert response["Cache-Control"] == "no-store"
    assert response["X-Content-Type-Options"] == "nosniff"
    assert response["Referrer-Policy"] == "same-origin"
    assert response.get("X-Frame-Options") == "DENY", (
        f"Native {status} responses must retain clickjacking protection"
    )
    assert "max-age=31536000" in response["Strict-Transport-Security"]
    assert "includeSubDomains" in response["Strict-Transport-Security"]
    assert b"synthetic-exception-secret" not in response.content
    assert b"attacker.test" not in response.content
    if status == 405:
        assert {method.strip() for method in response["Allow"].split(",")} == {
            "GET", "HEAD",
        }
    assert current_request_id() is None
"""
_LOG_TESTS = """
from io import StringIO


@pytest.mark.parametrize(
    ("path", "logger_name", "exception_type"),
    [
        ("/diagnostic/message", "app.feature", None),
        ("/diagnostic/chained", "app.feature", "RuntimeError"),
        ("/explode", "app.errors", "RuntimeError"),
    ],
    ids=["message", "handled-chain", "django-chain"],
)
def test_native_json_diagnostics_are_content_free(
    caplog, path, logger_name, exception_type,
):
    # Keep the production handler/filter/formatter; change only its output sink.
    console = next(
        handler for handler in logging.getLogger().handlers
        if isinstance(handler.formatter, JSONFormatter)
    )
    output = StringIO()
    previous = console.setStream(output)
    try:
        response = Client(raise_request_exception=False).get(
            path, secure=True, headers={"X-Request-ID": "native-log-request"},
        )
    finally:
        console.setStream(previous)

    assert response.status_code == (500 if logger_name == "app.errors" else 200)
    [record] = [record for record in caplog.records if record.name == logger_name]
    [event] = [
        json.loads(line) for line in output.getvalue().splitlines()
        if json.loads(line)["logger"] == logger_name
    ]
    for secret in (
        "synthetic-message-secret", "synthetic-exception-secret",
        "synthetic-cause-secret",
    ):
        assert secret not in record.getMessage(), "The filtered record leaked content"
        assert secret not in output.getvalue(), "JSON logs leaked message/traceback content"
        assert secret not in (record.exc_text or ""), "Cached traceback leaked content"
    assert event["event"] == (
        "http.unhandled_error" if logger_name == "app.errors" else "application.log"
    )
    assert event["request_id"] == response["X-Request-ID"] == "native-log-request"
    assert event["level"] == "ERROR"
    if exception_type:
        assert event["exception_type"] == exception_type
    assert current_request_id() is None
"""
_STARTUP = """
from app.wsgi import application
from django.test import Client

response = Client().get("/health/live", headers={"X-Request-ID": "startup-probe"})
assert response.status_code == 200
assert response.json() == {"status": "ok"}
assert response["X-Request-ID"] == "startup-probe"
"""


@pytest.fixture(scope="module")
def feature_project(renders: Renders, tmp_path_factory: pytest.TempPathFactory) -> Path:
    _require_django()
    project = renders.copy(_DJANGO, tmp_path_factory.mktemp("native") / "app")
    for relative, source in _FEATURE.items():
        path = project / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(dedent(source), encoding="utf-8")
    signing = {case: [config] for case, config in _SIGNING_CONFIGS.items()}
    signing["all"] = list(_SIGNING_CONFIGS.values())
    for case, configs in signing.items():
        apps = ["django.contrib.contenttypes.apps.ContentTypesConfig", *configs]
        (project / f"tests/signing_{case}_settings.py").write_text(
            f"from tests.feature_settings import *\nINSTALLED_APPS += {apps!r}\n",
            encoding="utf-8",
        )
    health_tests = project / "tests/test_health.py"
    health_tests.write_text(
        health_tests.read_text(encoding="utf-8") + _REQUEST_TESTS + _LOG_TESTS,
        encoding="utf-8",
    )
    return project


def test_native_feature_errors_keep_problem_and_security_headers(
    feature_project: Path,
) -> None:
    _run(
        feature_project,
        [
            "-m",
            "pytest",
            "-q",
            "--tb=short",
            "-p",
            "no:cacheprovider",
            "--ds=tests.feature_settings",
            "tests/test_health.py::test_native_feature_errors_keep_the_wire_contract",
        ],
        extra_environment=_ENVIRONMENT,
    )


def test_native_json_logs_drop_content_but_keep_event_type_and_request_id(
    feature_project: Path,
) -> None:
    _run(
        feature_project,
        [
            "-m",
            "pytest",
            "-q",
            "--tb=short",
            "-p",
            "no:cacheprovider",
            "--ds=tests.feature_settings",
            "tests/test_health.py::test_native_json_diagnostics_are_content_free",
        ],
        extra_environment=_ENVIRONMENT,
    )


@pytest.fixture(scope="module")
def signing_controls(feature_project: Path) -> Path:
    # A stateless health service still starts without a deployment secret.
    _run(feature_project, ["-c", _STARTUP], extra_environment=_ENVIRONMENT)
    _run(
        feature_project,
        ["-c", _STARTUP],
        extra_environment={
            **_ENVIRONMENT,
            "DJANGO_SETTINGS_MODULE": "tests.signing_all_settings",
            "APP_SECRET_KEY": _KEY,
        },
    )
    return feature_project


@pytest.mark.parametrize("case", list(_SIGNING_CONFIGS))
def test_wsgi_startup_requires_a_stable_key_only_for_signing_apps(
    signing_controls: Path, case: str
) -> None:
    result = _process(
        signing_controls,
        ["-c", _STARTUP],
        extra_environment={
            **_ENVIRONMENT,
            "DJANGO_SETTINGS_MODULE": f"tests.signing_{case}_settings",
        },
    )

    assert result.returncode != 0, (
        f"{_SIGNING_CONFIGS[case]} started WSGI without APP_SECRET_KEY; "
        "a check that only runs via manage.py check does not protect worker startup."
    )
    assert "APP_SECRET_KEY" in result.stdout + result.stderr
    assert _KEY not in result.stdout + result.stderr
