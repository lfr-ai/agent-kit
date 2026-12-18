"""Text inference orchestration over a caller-owned port."""

from collections.abc import Generator
from contextlib import contextmanager
from contextvars import ContextVar
import logging

from platform_kit_runtime.core.ai import AIError, TextGenerator, TextRequest, TextResult

_LOGGER = logging.getLogger(__name__)
_INFERENCE_ACTIVE = ContextVar("inference_active", default=False)


@contextmanager
def inference_diagnostics(*, logger: logging.Logger, event: str) -> Generator[None]:
    """Log a typed failure once at the outermost call, including joined tasks."""
    if _INFERENCE_ACTIVE.get():
        yield
        return
    token = _INFERENCE_ACTIVE.set(True)
    try:
        yield
    except AIError as error:
        logger.warning(event, extra={"ai_failure": error.code})
        raise
    finally:
        _INFERENCE_ACTIVE.reset(token)


class TextGenerationService:
    """Delegate inference through a port without importing a provider SDK."""

    def __init__(self, *, generator: TextGenerator) -> None:
        """Bind the caller-owned text generator.

        Args:
            generator (TextGenerator): Port whose caller owns configuration and lifetime.
        """
        self._generator = generator

    async def generate(self, *, request: TextRequest) -> TextResult:
        """Return the provider's text response and propagate typed failures.

        A standalone request logs its failure code. A composed agent run
        owns that diagnostic at its outer boundary.
        """
        with inference_diagnostics(logger=_LOGGER, event="ai.inference_failed"):
            return await self._generator.generate(request=request)
