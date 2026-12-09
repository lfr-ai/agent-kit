# Settings and security

Reviewed 2026-12-03.

## One mapping point

`environment.py` validates `APP_*` variables with pydantic-settings
(`env_prefix="APP_"`, `hide_input_in_errors=True`) and raises a
`ConfigurationError` that names variables, never values; `settings.py` is the
only module that turns those values into Django constants, annotated
`Final[T]`. Code reads `django.conf.settings`, never `os.environ`. `manage.py`,
`wsgi.py`, and `asgi.py` only write the environment
(`setdefault("DJANGO_SETTINGS_MODULE", "app.settings")`, SDK opt-outs); the
checker allows writes and flags reads.

| Setting | Source | Rule |
| --- | --- | --- |
| `DEBUG` | `APP_ENVIRONMENT` | Required stage (`local`, `dev`, `test`, `staging`, `prod`), no default; `DEBUG` only in `local` |
| `SECRET_KEY` | `APP_SECRET_KEY` | Without it, `secrets.token_urlsafe(64)` per process and `SECRET_KEY_CONFIGURED` is false; signing apps fail startup and the `app.E001` check |
| `ALLOWED_HOSTS` | `APP_ALLOWED_HOSTS` (JSON list) | Exactly as configured; required outside `local`; never `*`. Empty in `local`, where `DEBUG` allows localhost only; tests set `["testserver"]` |
| `SECURE_PROXY_SSL_HEADER` | Fixed | `("HTTP_X_FORWARDED_PROTO", "https")` only behind a proxy that overwrites the header (Container Apps ingress does) |
| `SECURE_SSL_REDIRECT`, `SECURE_HSTS_*`, `CSRF_COOKIE_SECURE` | Stage | On outside `local` |
| `CSRF_FAILURE_VIEW` | Fixed | `app.errors.permission_denied`: JSON 403 problem instead of an HTML page |
| `DATABASES` | `APP_POSTGRES_*` | See [database and migrations](database-and-migrations.md) |
| `LOGGING` | Fixed | stdout; see [operations](operations.md) |

Signing users: sessions, auth, messages, `signing`, password reset tokens.
A per-process random key breaks them across replicas and restarts, which is
why the [system check](../assets/apps.py.template) refuses that combination.
Rotate a real key with `SECRET_KEY_FALLBACKS`.

## Deployment checks

Run in CI with production-shaped synthetic values:

```text
APP_ENVIRONMENT=prod APP_ALLOWED_HOSTS='["api.example.test"]' \
  APP_SECRET_KEY=<generated> APP_POSTGRES_HOST=db.example.test \
  APP_POSTGRES_DATABASE=app APP_POSTGRES_USER=app APP_POSTGRES_PASSWORD=<synthetic> \
  python manage.py check --deploy --fail-level WARNING
```

Silence a check only in `SILENCED_SYSTEM_CHECKS` with a comment that states
the decision (the template silences `security.W021`, HSTS preload, because
preloading is a domain-owner decision).

## Middleware order

1. `app.middleware.RequestContextMiddleware`: request ID, `X-Request-ID`, and
   the `app.access` record, so probes and rejections are correlated too.
2. `app.health.HealthMiddleware`: answers probes before host validation and
   the HTTPS redirect.
3. `SecurityMiddleware`: HTTPS redirect, HSTS, `nosniff`.
4. `CommonMiddleware`: host validation through `request.get_host()`;
   `APPEND_SLASH=False` for an API so POST bodies are never redirected.
5. `CsrfViewMiddleware`: keep it. Views authenticated only by a bearer
   token (an `Authorization` header a browser never adds on its own) are
   decorated with `csrf_exempt`; cookie- or session-authenticated views keep
   CSRF. Rejections reach `CSRF_FAILURE_VIEW` (JSON 403), and the
   `django.security` logger stays at `CRITICAL` so rejected paths and hosts
   are not logged.
6. `XFrameOptionsMiddleware`.

## Cross-cutting HTTP concerns

| Concern | Default in the template | Add only when |
| --- | --- | --- |
| Request size | `DATA_UPLOAD_MAX_MEMORY_SIZE` (2.5 MiB) and `DATA_UPLOAD_MAX_NUMBER_FIELDS` stay at Django defaults | A route needs larger uploads: raise it for that need and stream files |
| Rate limiting | None in the worker; Front Door WAF or API Management limits per client at the edge | A business quota (per user or tenant) is needed: enforce it in the service with a shared store such as Redis |
| CORS | None: the SPA calls `/api` on the same origin through its proxy | A different origin must call the API: add `django-cors-headers` after `SecurityMiddleware` with an exact `CORS_ALLOWED_ORIGINS` list, never `*` with credentials |
| CSRF | `CsrfViewMiddleware` on; verified bearer-only views may use `csrf_exempt` | Cookie sessions are added: keep CSRF; add exact HTTPS `CSRF_TRUSTED_ORIGINS` only for approved cross-origin unsafe requests |
| Cookies | `CSRF_COOKIE_SECURE` outside `local`; no session cookies | Sessions are added: `SESSION_COOKIE_SECURE`, keep `SESSION_COOKIE_HTTPONLY` and `SameSite=Lax` |
| Request context | `X-Request-ID` plus `request_id`/`trace_id` on every record | Never needs per-view code |
| Response defaults | `RequestContextMiddleware` adds `Content-Security-Policy: default-src 'none'; frame-ancestors 'none'` and `Cache-Control: no-store` unless the view set them, matching the FastAPI runtime; `Referrer-Policy` stays Django's `same-origin` | A view serves cacheable or HTML content: set its own header. Admin or templates need a page policy; on Django 6.0+ prefer the built-in `SECURE_CSP` setting |
| Static files | None for an API | Admin or templates are added: `collectstatic` at build and WhiteNoise right after `SecurityMiddleware` |

Rate limiting in each worker (DRF throttles, `django-ratelimit` with a local
cache) counts per process, so it is not a denial-of-service control; the edge
is.

## Users and browser sign-in

Define a custom user model (`AUTH_USER_MODEL`) before the first migration
that adds `django.contrib.auth`; switching later is a manual migration. For
browser sign-in with Microsoft Entra ID, use `django-allauth` with the
Microsoft provider (OpenID Connect, PKCE) and server sessions. For an API
called by a same-origin SPA, server sessions with CSRF protection are also a
native option; the SPA sends the CSRF token on unsafe requests. Choose bearer
tokens only when that is the selected client/authentication contract: validate
Entra bearer headers and do not accept session/cookie authentication on
CSRF-exempt endpoints. A SPA does not itself require bearer authentication.

Add `SessionMiddleware`/`AuthenticationMiddleware` only with their apps and a
stable `APP_SECRET_KEY`; sessions precede authentication. Keep secure cookie
settings and test unsafe session requests with CSRF enforcement.

## Primary sources

- [Django 5.2 deployment checklist](https://docs.djangoproject.com/en/5.2/howto/deployment/checklist/)
- [Django 5.2 settings](https://docs.djangoproject.com/en/5.2/ref/settings/)
- [Django security middleware](https://docs.djangoproject.com/en/5.2/ref/middleware/)
- [Django 6.0 Content Security Policy](https://docs.djangoproject.com/en/6.0/ref/csp/)
- [Django system check framework](https://docs.djangoproject.com/en/5.2/topics/checks/)
- [Django CSRF protection](https://docs.djangoproject.com/en/5.2/ref/csrf/)
- [Customizing authentication: custom user model](https://docs.djangoproject.com/en/5.2/topics/auth/customizing/#using-a-custom-user-model-when-starting-a-project)
- [django-cors-headers](https://github.com/adamchainz/django-cors-headers)
- [django-allauth Microsoft provider](https://docs.allauth.org/en/latest/socialaccount/providers/microsoft.html)
- [Azure Front Door WAF rate limiting](https://learn.microsoft.com/en-us/azure/web-application-firewall/afds/waf-front-door-rate-limit)
- [pydantic-settings](https://docs.pydantic.dev/latest/concepts/pydantic_settings/)
