# Structured logging

Logs are an operational interface. Make them structured, low-volume,
request-correlated, and free of secrets and personal data.

## Rules

1. Use the standard library: `import logging` and
   `logger = logging.getLogger(__name__)` at module level. Do not import names
   from `logging` (`from logging import getLogger`); the qualified form keeps
   call sites recognizable and is enforced by the bundled checker.
2. Configure handlers and formatters once, in the composition root or the
   process entry point. Library and service modules never call
   `logging.basicConfig` or attach handlers.
3. Pass values as lazy arguments or `extra`, never pre-formatted strings:
   `logger.info("order confirmed", extra={"order_id": order.id})`. Avoid
   f-strings in log calls; they format even when the level is disabled and hide
   structure from log processors.
4. Log a failure once, at the boundary that handles it. A layer that re-raises
   does not log; a layer that translates and re-raises does not log either.
5. Use `logger.exception(...)` only inside an `except` block where the
   exception is handled; it attaches the traceback automatically.
6. Choose levels by audience:
   - `DEBUG`: diagnostic detail for developers; off in production by default.
   - `INFO`: business-relevant state changes (order confirmed, job finished).
   - `WARNING`: degraded but handled situations (retry, fallback used).
   - `ERROR`: a request or job failed and someone may need to act.
   - `CRITICAL`: the process cannot continue.
7. Never log credentials, tokens, full request bodies, or personal data. Log
   identifiers that let an operator look the record up instead.

## Event shape

Pass a stable, dotted, lowercase `event` and put variable data in fields; the
event defaults to `application.log`:

```python
logger.info(
    "invoice issued",
    extra={"event": "invoice.issued", "invoice_id": invoice.id},
)
```

The JSON formatter emits one object per line with the fields in this order:
`timestamp` (ISO 8601 UTC), `level`, `logger`, `event`, `request_id`,
`trace_id`, `message`, the event fields, then `exception_type` and
`exception_frames` (module, function and line; never exception text):

```json
{"timestamp": "2026-01-02T10:00:00+00:00", "level": "INFO",
 "logger": "billing.service", "event": "invoice.issued", "request_id": "req-42",
 "trace_id": null, "message": "invoice issued", "invoice_id": "inv-42"}
```

Use these names everywhere; never add variants such as `correlation_id`, `ts`
or `msg`. HTTP problem records add `http_status`, `problem_code` and
`instance`.

## Request context

The logging module is the one owner of the request `ContextVar`. Transport
middleware wraps each request or job in `bind_request_id(value)` (the HTTP
header is `X-Request-ID`); other modules read `current_request_id()` from the
logging module and never define their own. `RequestContextFilter` adds
`request_id` and `trace_id` (the active OpenTelemetry trace when installed,
otherwise `None`) to every record. Context variables are task-local in
`asyncio`, so concurrent requests do not leak identifiers into each other.

## Template

[logging_setup.py.template](../assets/logging_setup.py.template) builds the
configuration with `logging.config.dictConfig`: one handler, one
`JSONFormatter` with one frozenset of redacted field names, one
`RequestContextFilter`, one `PersonalDataFilter`, and an idempotent
`configure_logging(*, level, stream)`. `PersonalDataFilter` masks CPR numbers
in the message and in top-level string fields with `mask_cprs` from
[personal_data.py.template](../assets/personal_data.py.template), which also
holds the `CPR` value object (masked `str` and `repr`). `_ROUTED_LOGGERS`
strips Uvicorn's own handlers so server records reach the JSON handler, and
holds `uvicorn.access`, `httpx` and the Azure HTTP logging policy at
`WARNING`. Its `Extend:` section names where the next field goes.
[test_logging_setup.py.template](../assets/test_logging_setup.py.template)
verifies field order, context binding, redaction, CPR masking, logger routing
and exception diagnostics with an in-memory stream.

## Testing logs

- Assert on structured fields, not on formatted message text.
- Use pytest's `caplog` fixture for "was this event emitted" checks.
- Assert that secrets do not appear in any emitted record for code paths that
  handle them.

## Anti-patterns

| Anti-pattern | Why it hurts |
| --- | --- |
| `print` in service code | Bypasses levels, handlers, and redaction. |
| Logging then re-raising at every layer | Duplicate noise for one failure. |
| `logger.error(str(error))` | Loses the traceback and the exception type. |
| Catch-all `except Exception: logger.warning(...)` | Hides defects as warnings. |
| Building messages with f-strings | Eager formatting and unstructured output. |

## Sources

- [logging - Logging facility for Python](https://docs.python.org/3/library/logging.html)
- [Logging HOWTO](https://docs.python.org/3/howto/logging.html)
- [Logging Cookbook](https://docs.python.org/3/howto/logging-cookbook.html)
- [contextvars](https://docs.python.org/3/library/contextvars.html)
- [OWASP Logging Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/Logging_Cheat_Sheet.html)
