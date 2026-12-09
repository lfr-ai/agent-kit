"""Public creation API, readiness port and personal-data value objects."""

from typing import TYPE_CHECKING, Final

from platform_kit_runtime.config import RuntimeConfig
from platform_kit_runtime.core.personal_data import CPR, CPRFormatError, mask_cprs
from platform_kit_runtime.core.readiness import ProbeUnavailableError, ReadinessProbe

if TYPE_CHECKING:
    from platform_kit_runtime.composition import create_app

__all__: Final[list[str]] = [
    "CPR",
    "CPRFormatError",
    "ProbeUnavailableError",
    "ReadinessProbe",
    "RuntimeConfig",
    "create_app",
    "mask_cprs",
]


def __getattr__(name: str) -> object:
    """Return ``create_app`` on first use; raise ``AttributeError`` for other names.

    Importing any runtime submodule runs this package first, so the FastAPI
    composition root loads only when an application is actually created.
    """
    if name == "create_app":
        from platform_kit_runtime.composition import create_app  # noqa: PLC0415 - FastAPI loads only when an app is created

        return create_app
    message = f"module {__name__!r} has no attribute {name!r}"
    raise AttributeError(message)
