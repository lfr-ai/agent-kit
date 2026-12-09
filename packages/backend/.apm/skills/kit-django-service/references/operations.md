# Operations: health, serving, telemetry, logging

Reviewed 2026-12-03.

## Health

| Probe | Path | Checks | Failure |
| --- | --- | --- | --- |
| Liveness | `/health/live` | None | Restart the replica |
| Readiness | `/health/ready` | `SELECT 1`; per-connect and server statement limits only | 503 on database error, remove from rotation |

The [health middleware](../assets/health.py.template) follows the
request-context middleware in `MIDDLEWARE`. Azure Container Apps sends HTTP
probes straight to the replica, not through ingress, so the request is plain
HTTP with a host outside `ALLOWED_HOSTS`; answering before
`SecurityMiddleware` and `CommonMiddleware` avoids redirects and
`DisallowedHost`. Answer failures with the 503 problem document and no dependency detail, send
`Cache-Control: no-store` on every probe, and exclude both paths from tracing.

**Unresolved deployment budget:** the current 5-second `connect_timeout` and
default 5-second `statement_timeout` do not meet a 2-second Container Apps probe
deadline. They are not an end-to-end bound: DNS, multiple resolved addresses,
identity token acquisition, socket reads and connection health checks can add
time; migrations can explicitly disable the statement limit. Do not certify
readiness within 2 seconds or wrap the call in a thread timeout that leaves
I/O running. A transport-level cancellation/deadline design and aligned
deployment probe budget require separate qualification. No live database or
identity endpoint is exercised by the offline readiness tests.

The outer request-context boundary applies Django's native security and
clickjacking response hooks even when an early probe or rejected host bypasses
the inner chain. Native `HttpResponseNotAllowed` responses become generic
RFC 9457 JSON while retaining `Allow`, cookies and policy headers; stale entity
headers are removed. CSRF failures still use Django's configured failure view.

The optional Entra PostgreSQL backend owns a fresh managed-identity credential
context for each new connection's token acquisition. Context exit closes it on
success or failure; no cached credential singleton is closed by a request.
Azure identity/transport errors become chained `OperationalError` values,
which readiness maps to a generic 503. Actual identity retry latency,
credential transport behavior and PostgreSQL socket cancellation remain
deployment qualifications, not offline test claims.

Generated `tests.settings` removes inherited `APP_*`, `AZURE_*`, `OTEL_*` and
`APPLICATIONINSIGHTS_*` values and disables the Pydantic dotenv source before
importing production settings. Synthetic tests must not opt into WSGI export
or depend on a developer's database. Production still reads explicit
environment values over `.env`; errors identify variable names only.

Configuration validation rejects malformed allowed-host entries (schemes,
ports, wildcards, trailing dots, empty labels or whitespace), ports outside 1–65535 and blank
database host/name/user/password values. Native host forms include DNS names,
leading-dot domain suffixes and bracketed IPv6. TLS is required outside
`local`, and for Entra in every stage. Entra configuration must supply an
identity and must not supply a password; invalid identity/TLS combinations
never fall back to local password authentication.

## Serving

- WSGI with gunicorn `gthread`:
  `gunicorn app.wsgi --bind 0.0.0.0:8080 --workers 2 --threads 4 --worker-tmp-dir /dev/shm --no-control-socket`.
  Scale with replicas; size workers to the container CPU. `/dev/shm` keeps
  the worker heartbeat off a read-only root file system, and
  `--no-control-socket` skips the runtime control socket a container never uses.
- ASGI (`uvicorn app.asgi:application`) only when views and middleware are
  async end to end. Sync views under ASGI pay a thread switch per request and
  gain nothing; thread-sensitive sync code called outside a request runs on
  one shared thread.
- Async views: await async clients only; wrap unavoidable sync calls (ORM
  included) in `sync_to_async(thread_sensitive=True)`, never block the loop.
- Run as a non-root user with a read-only root file system. API-only images
  need no `collectstatic`; when templates or admin are added, run
  `collectstatic` at image build and serve with WhiteNoise.

## Telemetry

The [WSGI entry point](../assets/wsgi.py.template) asks `app.environment`
for the export settings (`APPLICATIONINSIGHTS_CONNECTION_STRING` and
`AZURE_CLIENT_ID`, both set by the Azure deployment) and, only when they are
present, installs a traces-only pipeline before `get_wsgi_application()`:
`AzureMonitorTraceExporter` authenticated with
`ManagedIdentityCredential(client_id=...)`, because the Application Insights
resource disables local (key) authentication, behind a `BatchSpanProcessor`.
It sets the exporter's background-metric opt-outs first, then calls
`DjangoInstrumentor().instrument(excluded_urls="health/live,health/ready", request_hook=...)`
once. The hook overwrites raw URL attributes (`url.path`, `url.query`,
`url.full`, `http.url`, `http.target`); the route template (`http.route`)
remains for grouping. Logs and metrics are not exported; stdout reaches the
platform's log store.

## Logging

`LOGGING` is a `dictConfig` mapping with one stdout handler, applied once by
Django; the platform collects it. The
[logging module](../assets/logging.py.template) adds `RequestContextFilter`,
which copies `request_id` (and the active `trace_id` when telemetry is on,
otherwise `null`) onto every record, and `JSONFormatter`, which writes one JSON
object per line in a fixed order: `timestamp` (UTC, milliseconds), `level`,
`logger`, `event`, `request_id`, `trace_id`, the fields `EVENT_FIELDS` declares
for that logger, then `module`, `function`, `line` and exception identifiers.
Add a structured field only by extending `EVENT_FIELDS`.

The [request-context middleware](../assets/middleware.py.template) runs
first. It keeps an inbound
`X-Request-ID` that matches `[A-Za-z0-9._:+/=-]{1,128}` and otherwise issues a
UUID4. It binds the ID with `bind_request_id` from the logging module, the only
owner of request context, for the whole request, echoes it
on the response, and writes one `app.access` record per request with the
method, route template, status, and duration. Health probes log at `DEBUG`, so
they stay quiet at `INFO`. Paths, query strings, and client addresses are never
logged; gunicorn's own access log stays off.

Every problem response is logged exactly once by
[problem_response](../assets/problems.py.template) on `app.problems` with
`http_status`, `problem_code` and `instance` (`WARNING` for 4xx, `ERROR` for
5xx); an unexpected exception is logged once more by `server_error` as
`http.unhandled_error` with its exception class and frames. Set
`django.request` to `CRITICAL` so Django's own copies, which name the raw path,
are dropped, and `django.security` to `CRITICAL`: its `SuspiciousOperation`
records (such as `DisallowedHost`) echo client input, and the 400 or 403
problem plus its access record are the signal. Give the `django` logger no
handlers of its own so records are not duplicated. Like the FastAPI runtime, JSON diagnostics omit messages,
exception text, source paths, source lines and locals. The filter also clears
message arguments, cached exception text and exception objects before later
handlers see the record. Bounded logger, module, function, source-line number,
exception class and at most 16 frame identifiers retain error attribution;
declared events, request/trace IDs and the access producer's route template
remain available. Never put secrets or personal data in any structured field.

As a backstop, `JSONFormatter` passes every emitted string through
`mask_personal_data`, which replaces the digits of Danish CPR numbers
(`0101901234`, `010190-1234`, not inside a longer token) with `*`. A
client can send a CPR as `X-Request-ID`; it is echoed back unchanged but
logged as `******-****`. Add another personal-data shape as one more
alternative in `_PERSONAL_DATA`. `LOGGING` caps the `azure` logger at `WARNING`, because the
Azure SDK credential and HTTP pipeline write `INFO` records per token request
and trace export.

## Primary sources

- [Azure Container Apps health probes](https://learn.microsoft.com/en-us/azure/container-apps/health-probes)
- [Deploying Django with Gunicorn](https://docs.djangoproject.com/en/5.2/howto/deployment/wsgi/gunicorn/)
- [Gunicorn settings](https://gunicorn.org/reference/settings/)
- [Deploying Django with ASGI](https://docs.djangoproject.com/en/5.2/howto/deployment/asgi/)
- [Django asynchronous support](https://docs.djangoproject.com/en/5.2/topics/async/)
- [Django logging](https://docs.djangoproject.com/en/5.2/topics/logging/)
- [Azure SDK for Python logging](https://learn.microsoft.com/en-us/azure/developer/python/sdk/azure-sdk-logging)
- [OpenTelemetry Django instrumentation](https://opentelemetry-python-contrib.readthedocs.io/en/latest/instrumentation/django/django.html)
- [Azure Monitor OpenTelemetry for Python](https://learn.microsoft.com/en-us/azure/azure-monitor/app/opentelemetry-enable)
- [Microsoft Entra authentication for Application Insights](https://learn.microsoft.com/en-us/azure/azure-monitor/app/azure-ad-authentication)
- [WhiteNoise with Django](https://whitenoise.readthedocs.io/en/stable/django.html)
