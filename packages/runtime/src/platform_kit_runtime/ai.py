"""Public opt-in AI facade and composition root; import does not load the OpenAI SDK."""

from contextlib import AsyncExitStack
from typing import Final

from platform_kit_runtime.application.ai import TextGenerationService
from platform_kit_runtime.core.ai import (
    AIAuthenticationError,
    AIConfigurationError,
    AIDependencyError,
    AIError,
    AIFinishReason,
    AIMessage,
    AIProtocolError,
    AIRole,
    AIUnavailableError,
    AIUsage,
    AsyncTokenProvider,
    TextGenerationConfig,
    TextGenerator,
    TextRequest,
    TextResult,
    validate_token_provider,
)

__all__: Final[list[str]] = [
    "AIAuthenticationError",
    "AIConfigurationError",
    "AIDependencyError",
    "AIError",
    "AIFinishReason",
    "AIMessage",
    "AIProtocolError",
    "AIRole",
    "AIUnavailableError",
    "AIUsage",
    "AsyncTokenProvider",
    "TextGenerationConfig",
    "TextGenerator",
    "TextRequest",
    "TextResult",
    "create_text_generator",
]


def create_text_generator(
    *,
    config: TextGenerationConfig,
    token_provider: AsyncTokenProvider | None = None,
    stack: AsyncExitStack | None = None,
) -> TextGenerator:
    """Return async chat inference over Azure v1 or an explicit compatible gateway.

    It uses the optional OpenAI SDK's chat completions against the configured
    Azure OpenAI or Foundry ``/openai/v1/`` endpoint, or an opt-in
    ``gateway/<job-alias>`` with an explicit v1 base and virtual key. It is a
    stateless chat interface, not an HTTP endpoint or agent, and sets no SDK
    settings globally. No LiteLLM or upstream provider SDK is loaded.
    Core validation rejects authentication/provider mismatches before SDK loading.

    Args:
        config (TextGenerationConfig): Explicit provider and authentication settings.
        token_provider (AsyncTokenProvider | None): Required only with Entra mode.
            Called for every inference within its total deadline; the caller owns
            credential renewal and cleanup, including failed application startup.
        stack: Optional application lifespan stack that closes the SDK pool.

    Returns:
        TextGenerator: Typed text-only inference with sanitized errors.

    Raises:
        AIDependencyError: The optional SDK is unavailable or incompatible.
    """
    validate_token_provider(config=config, token_provider=token_provider)
    from platform_kit_runtime.infrastructure.azure_openai import (  # noqa: PLC0415 - SDK adapter is opt-in composition only
        OpenAITextGenerator,
        load_openai,
    )

    sdk = load_openai()
    if sdk is None:
        raise AIDependencyError from AIError()
    generator = OpenAITextGenerator(
        config=config, sdk=sdk, token_provider=token_provider
    )
    if stack is not None:
        stack.push_async_callback(generator.close)
    return TextGenerationService(generator=generator)
