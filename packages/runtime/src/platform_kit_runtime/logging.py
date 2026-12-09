"""Opt-in console logging composition; importing this facade changes nothing.

Extend:
    Route another logger by adding its name to ``_ROUTED_LOGGERS``; a new log
    field belongs in ``ConsoleFormatter``'s allowlist, not here.
"""

import logging
import logging.config

from platform_kit_runtime.infrastructure.console import ConsoleFormatter
from platform_kit_runtime.infrastructure.telemetry import RequestContextFilter

__all__ = ["ConsoleFormatter", "configure_console_logging"]

_HANDLER = "console"
_ROUTED_LOGGERS = ("app", "platform_kit_runtime", "uvicorn", "uvicorn.error")
_ACCESS_LOGGER = "uvicorn.access"


def configure_console_logging() -> None:
    """Replace console handlers with one INFO JSON stdout sink; never export logs.

    Repeated calls do not accumulate handlers. Call during process startup, not
    during requests. Owns root, ``app``, runtime and Uvicorn logging configuration;
    disables raw Uvicorn access records. Health access events remain DEBUG.
    Third-party loggers report WARNING and above: their messages are dropped by
    the formatter, so their INFO records (such as per-request client lines) are noise.
    """
    logging.config.dictConfig(
        {
            "version": 1,
            "disable_existing_loggers": False,
            "formatters": {"console": {"()": ConsoleFormatter}},
            "filters": {"request": {"()": RequestContextFilter}},
            "handlers": {
                _HANDLER: {
                    "class": "logging.StreamHandler",
                    "stream": "ext://sys.stdout",
                    "level": "INFO",
                    "formatter": "console",
                    "filters": ["request"],
                }
            },
            "root": {"level": "WARNING", "handlers": [_HANDLER]},
            "loggers": {
                **{
                    name: {"level": "INFO", "handlers": [_HANDLER], "propagate": False}
                    for name in _ROUTED_LOGGERS
                },
                _ACCESS_LOGGER: {"handlers": [], "propagate": False},
            },
        }
    )
    # dictConfig has no key for ``Logger.disabled``.
    logging.getLogger(_ACCESS_LOGGER).disabled = True
