# Testing a Django service

Reviewed 2026-11-23. The test-first loop follows `kit-test-first`; this
reference covers the Django boundary with pytest-django.

## Configure

Use an installed project test environment with Django and pytest-django.
Keep synthetic tests isolated from the developer's environment and `.env`;
the production settings loader deliberately reads both sources.
Use a disposable PostgreSQL service and never point tests or migration checks
at a live/shared database. DRF tests additionally require the project's
explicitly selected DRF dependency and authentication configuration.

```toml
[tool.pytest.ini_options]
DJANGO_SETTINGS_MODULE = "tests.settings"
pythonpath = ["src", "."]
```

```python
# tests/settings.py: pytest-django imports it before any fixture runs.
import os

from app.environment import Settings

for name in tuple(os.environ):
    if name.startswith(("APP_", "AZURE_", "OTEL_", "APPLICATIONINSIGHTS_")):
        del os.environ[name]
Settings.model_config["env_file"] = None
os.environ["APP_ENVIRONMENT"] = "test"
os.environ["APP_ALLOWED_HOSTS"] = '["testserver"]'
os.environ["APP_POSTGRES_HOST"] = "127.0.0.1"
os.environ["APP_POSTGRES_PORT"] = "5432"
os.environ["APP_POSTGRES_DATABASE"] = "app"
os.environ["APP_POSTGRES_USER"] = "app"
os.environ["APP_POSTGRES_PASSWORD"] = "synthetic-test-password"
os.environ["APP_POSTGRES_REQUIRE_TLS"] = "true"
os.environ["APP_POSTGRES_ENTRA_AUTHENTICATION"] = "false"

from app.settings import *  # noqa: E402,F403 - isolate sources before loading settings
```

This matches the generated isolation boundary: discard inherited settings,
disable dotenv, then supply synthetic values; `setdefault` would preserve
contamination. The test stage gets `testserver` from
`APP_ALLOWED_HOSTS`, not a settings fallback. Session/auth tests also need a
stable synthetic `APP_SECRET_KEY` satisfying the project's key validation.
For driver-backed tests, provision an isolated TLS-enabled PostgreSQL fixture
and deliberately configure its test database. The generated health tests use
connection fakes; they do not certify the local Compose database or real TLS.

## Fixtures

| Need | Fixture or marker |
| --- | --- |
| HTTP requests | `client` (`client.get(path, secure=True)` past the HTTPS redirect) |
| Override a setting for one test | `settings` |
| Database access | `@pytest.mark.django_db`, only where needed; others are blocked |
| Query budget | `django_assert_num_queries(n)` |
| Commit hooks | `django_capture_on_commit_callbacks` |
| Real commit/rollback or row locking | `@pytest.mark.django_db(transaction=True)`; ordinary wrapped tests can hide transaction mistakes |
| Optional DRF HTTP client | `rest_framework.test.APIClient`; enable CSRF checks explicitly when testing session security |

## Required cases

The [test template](../assets/test_health.py.template) covers:

- liveness without a database, and probes over HTTP with a replica address;
- readiness 200 with the test database and 503 when the cursor fails;
- unknown routes returning `application/problem+json` without echoing the path,
  with members in contract order, a `urn:uuid` `instance`,
  `Cache-Control: no-store`, and exactly one `app.problems` record;
- `ServiceError` subclasses resolving through the `PROBLEMS` MRO lookup;
- JSON log lines starting with `timestamp`, then `request_id` and `trace_id`;
- CPR numbers masked by `mask_personal_data`, including a CPR-shaped request ID;
- the default `Content-Security-Policy` on every response;
- a CSRF rejection (`Client(enforce_csrf_checks=True)`) returning the JSON 403;
- the Entra backend turning a token failure into `OperationalError`;
- the HTTPS redirect outside the local stage;
- zero database queries for the version view;
- `check --deploy --fail-level WARNING` and `makemigrations --check --dry-run`;
- the `app.E001` signing-key check and startup enforcement.

Add per endpoint: success, validation error, 404, 405, and each mapped error.
Run against PostgreSQL in CI (a service container), not SQLite, so
migrations, constraints, and SQL match production.

## API and authentication cases

Follow [API and DRF](api-and-drf.md) for the behavior being tested; the health
template does not cover DRF serializers, permissions, or schema generation.

- Assert status, media type, body shape, and required headers for valid input,
  missing/null/malformed fields, unsupported methods, missing resources,
  conflicts, and unexpected failures. Run error-rendering tests with
  `DEBUG=False`; use `Client(raise_request_exception=False)` when checking an
  unhandled 500 response. The shipped middleware normalizes native
  `HttpResponseNotAllowed` while preserving `Allow`; DRF's errors still need an
  explicit reviewed error contract.
- Session/cookie endpoints: use `Client(enforce_csrf_checks=True)` or
  `APIClient(enforce_csrf_checks=True)`. Exercise an authenticated unsafe
  request without a token, an invalid token, and a valid CSRF cookie/token
  pair with an accepted HTTPS origin. Include login CSRF; anonymous DRF
  requests do not get the authenticated-session CSRF check.
- Bearer-only endpoints: exercise the real authentication path with missing,
  malformed, and rejected credentials, then valid synthetic credentials;
  for JWTs include expiry and invalid signatures. Confirm no cookie fallback
  bypasses authentication or CSRF policy.
  Expect 401 versus 403 and `WWW-Authenticate` according to the configured
  authentication scheme, not one universal assertion.
- With DRF, `force_authenticate()` is useful for isolated permission/view
  tests but bypasses authentication; it cannot prove token validation or
  session CSRF. Keep separate credential-bearing HTTP tests.
- Verify tenant/owner isolation for lists, detail lookups, writes, and custom
  actions. Check that users cannot assign another owner, submit related IDs
  outside their scope, or retrieve private fields. Test pagination limits and
  stable ordering, and query budgets with multiple related objects.
- For throttles, exercise the documented limit, key isolation, headers,
  concurrency tolerance, and store failure policy. Test the selected schema
  export and compare it with HTTP responses, not Python annotations.

Run the consumer project's focused endpoint tests and
[migration checks](database-and-migrations.md) using its existing no-sync
runner. A passing static scan is not HTTP, database, or authentication
evidence. Fix unexpected framework-default responses at their actual
boundary rather than weakening contract assertions.

## Static checks

- Ruff: enable `DJ` (flake8-django) for Django projects, like `FAST` for
  FastAPI ones.
- ty has no Django plugin; mypy users may add `django-stubs`.
- [check_django_settings.py](../assets/check_django_settings.py) for
  settings literals, environment reads, raw SQL, and blocking async calls.

## Primary sources

- [pytest-django configuration](https://pytest-django.readthedocs.io/en/latest/configuring_django.html)
- [pytest-django helpers](https://pytest-django.readthedocs.io/en/latest/helpers.html)
- [pytest-django database access](https://pytest-django.readthedocs.io/en/latest/database.html)
- [Django 5.2 testing](https://docs.djangoproject.com/en/5.2/topics/testing/)
- [Django 5.2 testing tools](https://docs.djangoproject.com/en/5.2/topics/testing/tools/)
- [DRF testing and authentication shortcuts](https://www.django-rest-framework.org/api-guide/testing/)
- [Ruff rules (flake8-django)](https://docs.astral.sh/ruff/rules/)
