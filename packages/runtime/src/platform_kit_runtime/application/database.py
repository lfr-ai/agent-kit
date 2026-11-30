"""Unit-of-work orchestration over the transactional session port."""

from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
import logging

from platform_kit_runtime.core.database import TransactionalSession

_LOGGER = logging.getLogger(__name__)


@asynccontextmanager
async def transaction[SessionT: TransactionalSession](
    *, session: SessionT
) -> AsyncGenerator[SessionT]:
    """Yield ``session``; commit when the block completes, else roll back and re-raise.

    Any exception from the block or from ``commit``, including cancellation,
    triggers one rollback attempt before the same exception propagates. A failed
    rollback logs one warning with its error type, never exception content, and
    cannot replace the primary failure. The caller still owns and closes the
    session.
    """
    try:
        yield session
        await session.commit()
    except BaseException:
        try:
            await session.rollback()
        except BaseException as error:  # noqa: BLE001 - cleanup must not replace the primary failure
            _LOGGER.warning(
                "Transaction rollback failed; preserving the primary failure",
                extra={
                    "event": "runtime.database_rollback_failed",
                    "error_type": type(error).__name__,
                },
            )
        raise
