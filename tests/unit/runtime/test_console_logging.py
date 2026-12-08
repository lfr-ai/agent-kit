"""Regression coverage for opt-in, content-free console diagnostics."""

import json
import logging
import subprocess
import sys

import pytest

from platform_kit_runtime.logging import ConsoleFormatter

_TIMEOUT_SECONDS = 60


def test_console_configuration_is_opt_in_idempotent_and_uses_stdout() -> None:
    script = """
import json, logging, sys
before = tuple(logging.getLogger().handlers)
from platform_kit_runtime.logging import configure_console_logging
assert tuple(logging.getLogger().handlers) == before
configure_console_logging()
configure_console_logging()
logging.getLogger("app.service").info("credential-leak-sentinel")
logging.getLogger("uvicorn.access").info("credential-leak-sentinel")
logging.getLogger("httpx").info("credential-leak-sentinel")
logging.getLogger("vendor").warning("credential-leak-sentinel")
root = logging.getLogger()
[handler] = root.handlers
assert handler.stream is sys.stdout and handler.level == logging.INFO
assert root.level == logging.WARNING
for name in ("app", "platform_kit_runtime", "uvicorn", "uvicorn.error"):
    routed = logging.getLogger(name)
    assert routed.handlers == [handler], name
    assert routed.level == logging.INFO and not routed.propagate, name
access = logging.getLogger("uvicorn.access")
assert access.disabled and not access.handlers and not access.propagate
"""
    result = subprocess.run(  # noqa: S603 - fixed offline interpreter probe
        [sys.executable, "-c", script],
        capture_output=True,
        text=True,
        check=False,
        timeout=_TIMEOUT_SECONDS,
    )
    assert result.returncode == 0, result.stderr
    assert result.stderr == ""
    events = [json.loads(line) for line in result.stdout.splitlines()]
    assert [(event["logger"], event["level"]) for event in events] == [
        ("app.service", "INFO"),
        ("vendor", "WARNING"),
    ]
    assert {event["event"] for event in events} == {"application.log"}
    assert "credential-leak-sentinel" not in result.stdout


def test_console_discards_foreign_http_fields_and_nonfinite_values() -> None:
    record = logging.makeLogRecord(
        {
            "name": "vendor",
            "msg": "credential-leak-sentinel",
            "event": "https://private.invalid/credential-leak-sentinel",
            "http_route": "/credential-leak-sentinel",
            "duration_ms": float("nan"),
        }
    )
    output = ConsoleFormatter().format(record)
    assert json.loads(output)["event"] == "unknown"
    assert "credential-leak-sentinel" not in output
    assert "duration_ms" not in json.loads(output)


def test_console_emits_utc_timestamp_from_record_creation_first() -> None:
    record = logging.makeLogRecord(
        {"name": "app.service", "msg": "done", "created": 1_767_225_600.5}
    )

    event = json.loads(ConsoleFormatter().format(record))

    assert next(iter(event)) == "timestamp"
    assert event["timestamp"] == "2026-01-01T00:00:00.500000+00:00"
    assert list(event)[1:4] == ["level", "event", "logger"]


def test_console_ignores_explicitly_disabled_exception_info() -> None:
    record = logging.makeLogRecord(
        {"name": "app.service", "msg": "handled", "exc_info": False}
    )
    event = json.loads(ConsoleFormatter().format(record))
    assert event["event"] == "application.log"
    assert "exception_type" not in event


@pytest.mark.parametrize(
    ("request_id", "logged"),
    [
        ("trace:abc+d/e=", "trace:abc+d/e="),
        ("a b", "unknown"),
        ("x" * 129, "unknown"),
    ],
    ids=["punctuated", "space", "oversized"],
)
def test_console_logs_exactly_the_request_ids_the_runtime_echoes(
    request_id: str, logged: str
) -> None:
    # A problem's instance joins its log records through the echoed request ID.
    record = logging.makeLogRecord(
        {"name": "platform_kit_runtime.access", "msg": "done", "request_id": request_id}
    )
    assert json.loads(ConsoleFormatter().format(record))["request_id"] == logged


def test_configured_console_retains_safe_rollback_error_type() -> None:
    script = """
import asyncio

from platform_kit_runtime.database import transaction
from platform_kit_runtime.logging import configure_console_logging


class Session:
    async def commit(self) -> None:
        pass

    async def rollback(self) -> None:
        raise OSError(
            "Rollback failed for synthetic-person@example.invalid: "
            "credential-leak-sentinel"
        )


primary = LookupError("primary-credential-sentinel")


async def run() -> None:
    try:
        async with transaction(session=Session()):
            raise primary
    except LookupError as propagated:
        assert propagated is primary
    else:
        raise AssertionError("The primary failure did not propagate")


configure_console_logging()
asyncio.run(run())
"""
    result = subprocess.run(  # noqa: S603 - fixed offline interpreter probe
        [sys.executable, "-B", "-c", script],
        capture_output=True,
        text=True,
        check=False,
        timeout=_TIMEOUT_SECONDS,
    )
    assert result.returncode == 0, result.stderr
    assert result.stderr == ""
    [event] = [json.loads(line) for line in result.stdout.splitlines()]
    assert event["logger"] == "platform_kit_runtime.application.database"
    assert event["event"] == "runtime.database_rollback_failed"
    assert event["level"] == "WARNING"
    assert event["error_type"] == "OSError"
    assert not {
        "exception_type",
        "exception_frames",
        "exc_info",
        "message",
        "msg",
    }.intersection(event)
    assert "credential-leak-sentinel" not in result.stdout
    assert "primary-credential-sentinel" not in result.stdout
    assert "synthetic-person@example.invalid" not in result.stdout
    assert "Traceback" not in result.stdout


@pytest.mark.parametrize(
    ("error_type", "expected"),
    [
        ("OSError", "OSError"),
        ("OSError: credential-leak-sentinel", "unknown"),
        ("synthetic-person@example.invalid", "unknown"),
        ("E" * 161, "unknown"),
        (None, "unknown"),
        (7, "unknown"),
    ],
    ids=["identifier", "message", "personal-data", "oversized", "none", "integer"],
)
def test_console_bounds_runtime_error_type_without_copying_arbitrary_extras(
    error_type: object, expected: str
) -> None:
    record = logging.makeLogRecord(
        {
            "name": "platform_kit_runtime.application.database",
            "msg": "credential-leak-sentinel",
            "error_type": error_type,
            "connection_info": "credential-leak-sentinel",
        }
    )

    output = ConsoleFormatter().format(record)
    event = json.loads(output)

    assert event["error_type"] == expected
    assert "connection_info" not in event
    assert "credential-leak-sentinel" not in output
    assert "synthetic-person@example.invalid" not in output


@pytest.mark.parametrize(
    "fields",
    [
        {"name": "platform_kit_runtime.application.database"},
        {"name": "vendor", "error_type": "OSError"},
    ],
    ids=["absent", "foreign"],
)
def test_console_omits_absent_or_foreign_error_type(fields: dict[str, str]) -> None:
    record = logging.makeLogRecord(fields)

    assert "error_type" not in json.loads(ConsoleFormatter().format(record))
