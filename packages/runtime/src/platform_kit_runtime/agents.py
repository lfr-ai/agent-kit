"""Opt-in bounded agents. Importing this facade does not load provider SDKs."""

from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from typing import Final

from platform_kit_runtime.application.agent_jobs import AgentJobs
from platform_kit_runtime.application.agents import AgentService
from platform_kit_runtime.core.agent_jobs import (
    AgentJob,
    AgentJobError,
    AgentJobStore,
    JobState,
)
from platform_kit_runtime.core.agents import (
    AgentChat,
    AgentResult,
    AgentRoute,
    AgentRunner,
    AgentTurn,
    DecisionConfig,
    DecisionRouter,
    RoutingDecision,
    ToolCall,
    ToolResult,
)
from platform_kit_runtime.core.ai import (
    AIConfigurationError,
    AIDependencyError,
    AsyncTokenProvider,
    TextGenerationConfig,
    TextGenerator,
    validate_token_provider,
)
from platform_kit_runtime.infrastructure.agent_chat import AzureAgentChat
from platform_kit_runtime.infrastructure.azure_openai import (
    has_ambient_headers,
    load_openai,
    open_client,
    sanitized_tokens,
    token_rejected,
)

__all__: Final[list[str]] = [
    "AgentChat",
    "AgentJob",
    "AgentJobError",
    "AgentJobStore",
    "AgentJobs",
    "AgentResult",
    "AgentRoute",
    "AgentRunner",
    "AgentService",
    "AgentTurn",
    "DecisionConfig",
    "DecisionRouter",
    "JobState",
    "RoutingDecision",
    "ToolCall",
    "ToolResult",
    "open_agent_runner",
]


@asynccontextmanager
async def open_agent_runner(
    *,
    decision: DecisionConfig,
    config: TextGenerationConfig,
    token_provider: AsyncTokenProvider,
    decision_token_provider: AsyncTokenProvider,
    generator: TextGenerator,
) -> AsyncGenerator[AgentRunner]:
    """Open pooled Decision and manager clients without contacting either model.

    The caller owns the generator and credential lifetime. Use the Azure AI
    scope for chat and the Cognitive Services scope for Decision. The caller
    must authorize each request before calling the runner.
    """
    validate_token_provider(config=config, token_provider=token_provider)
    if not config.entra_authentication or not callable(decision_token_provider):
        raise AIConfigurationError
    if has_ambient_headers() or config.num_retries:
        raise AIConfigurationError
    sdk = load_openai()
    if sdk is None:
        raise AIDependencyError
    try:
        from aiohttp import ClientSession, ClientTimeout, DummyCookieJar  # noqa: PLC0415 - optional AI transport

        from platform_kit_runtime.infrastructure.azure_decision import (  # noqa: PLC0415 - adapter depends on the optional transport
            AzureDecisionRouter,
        )
    except ImportError as error:
        raise AIDependencyError from error

    async with ClientSession(
        timeout=ClientTimeout(total=config.timeout_seconds), cookie_jar=DummyCookieJar()
    ) as session:
        router = AzureDecisionRouter(
            config=decision,
            session=session,
            token=sanitized_tokens(decision_token_provider, rejected=token_rejected),
        )
        client = open_client(
            sdk=sdk,
            base_url=config.api_base,
            api_key=sanitized_tokens(token_provider, rejected=token_rejected),
            api_version=config.api_version,
            timeout_seconds=config.timeout_seconds,
            num_retries=0,
        )
        try:
            yield AgentService(
                router=router,
                chat=AzureAgentChat(config=config, client=client, sdk=sdk),
                generator=generator,
                threshold=decision.threshold,
                timeout_seconds=config.timeout_seconds,
            )
        finally:
            await client.close()
