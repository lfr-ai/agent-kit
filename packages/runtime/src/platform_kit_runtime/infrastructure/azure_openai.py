"""Shared OpenAI SDK boundary for Azure v1 and opt-in compatible gateway chat."""

import asyncio
from collections.abc import Awaitable, Callable
from http import HTTPStatus
from importlib import import_module
import os
from typing import NoReturn, Protocol, runtime_checkable
from urllib.parse import urlsplit, urlunsplit

from platform_kit_runtime.core.ai import (
    AIAuthenticationError,
    AIConfigurationError,
    AIError,
    AIFinishReason,
    AIProtocolError,
    AIRole,
    AIUnavailableError,
    AIUsage,
    AsyncTokenProvider,
    TextGenerationConfig,
    TextRequest,
    TextResult,
    validate_token_provider,
)
from platform_kit_runtime.core.telemetry import InferenceTracer, SilentInferenceTracer
from platform_kit_runtime.core.validation import (
    OPENAI_V1_PATH,
    AzureModelRoute,
    is_gateway_model_selector,
    is_nonblank,
    split_model_selector,
)

_API_VERSION_QUERY = "api-version"
# Read by the SDK and merged over its auth header; an override cannot remove it.
_AMBIENT_HEADERS_VARIABLE = "OPENAI_CUSTOM_HEADERS"

type APIKeySource = str | Callable[[], Awaitable[str]]


class AsyncCreate(Protocol):
    """One SDK resource whose ``create`` call returns an untrusted response."""

    async def create(self, **kwargs: object) -> object:
        """Return one untrusted SDK response for the explicit ``kwargs``."""
        ...


class ChatResource(Protocol):
    """The SDK ``chat`` namespace."""

    @property
    def completions(self) -> AsyncCreate:
        """Chat completions resource."""
        ...


class OpenAIClient(Protocol):
    """Minimal async client surface used by the adapters.

    The settable attributes are the SDK's ambient ``OPENAI_*`` fallbacks.
    """

    organization: str | None
    project: str | None
    admin_api_key: str | None
    webhook_secret: str | None

    async def close(self) -> None:
        """Release the client's connection pool."""
        ...

    @property
    def chat(self) -> ChatResource:
        """Chat namespace."""
        ...

    @property
    def embeddings(self) -> AsyncCreate:
        """Embeddings resource."""
        ...


@runtime_checkable
class OpenAIClientModule(Protocol):
    """Minimal released SDK surface, isolated from its overloaded signatures."""

    AsyncOpenAI: Callable[..., OpenAIClient]
    AuthenticationError: type[Exception]
    PermissionDeniedError: type[Exception]
    BadRequestError: type[Exception]
    NotFoundError: type[Exception]
    UnprocessableEntityError: type[Exception]
    APITimeoutError: type[Exception]
    APIConnectionError: type[Exception]
    RateLimitError: type[Exception]
    InternalServerError: type[Exception]
    APIStatusError: type[Exception]
    APIResponseValidationError: type[Exception]


@runtime_checkable
class SDKResponse(Protocol):
    """Parsed SDK response; only its plain ``model_dump`` is trusted."""

    def model_dump(self, *, warnings: bool = True) -> object:
        """Return the response as plain, still unvalidated data."""
        ...


def load_openai() -> OpenAIClientModule | None:
    """Return the optional ``openai`` module, or ``None`` if missing or incompatible."""
    try:
        sdk = import_module("openai")
    except Exception:  # noqa: BLE001 - optional import failures must not expose vendor diagnostics
        return None
    return sdk if isinstance(sdk, OpenAIClientModule) else None


def has_ambient_headers() -> bool:
    """Return whether ``OPENAI_CUSTOM_HEADERS`` would inject headers into a client."""
    return _AMBIENT_HEADERS_VARIABLE in os.environ


def v1_base_url(*, model: str, api_base: str) -> str:
    """Return the SDK base URL for a validated Azure or gateway selector.

    ``gateway/`` selectors preserve the explicit v1 base, including path prefixes.
    ``openai/`` selectors also use ``api_base`` unchanged: it is the full
    ``/openai/v1/`` base, or a loopback OpenAI-compatible development server.
    ``azure/`` and ``azure_ai/`` selectors keep their configuration shape, a
    resource endpoint that validation requires to have no path, and reach the
    same v1 API at that origin.

    Args:
        model (str): Validated deployment or gateway job selector.
        api_base (str): Validated service endpoint.

    Returns:
        str: Base URL for ``AsyncOpenAI``.
    """
    route, _ = split_model_selector(model)
    if route == AzureModelRoute.OPENAI or is_gateway_model_selector(model):
        return api_base
    parts = urlsplit(api_base)
    return urlunsplit((parts.scheme, parts.netloc, OPENAI_V1_PATH, "", ""))


def open_client(
    *,
    sdk: OpenAIClientModule,
    base_url: str,
    api_key: APIKeySource,
    api_version: str | None,
    timeout_seconds: float,
    num_retries: int,
) -> OpenAIClient:
    """Return a client bound to one v1 endpoint, without ambient SDK settings.

    The SDK fills organization, project, admin key and webhook secret from
    ``OPENAI_*`` variables; neither route uses them, so they are cleared.
    Callers reject ``OPENAI_CUSTOM_HEADERS`` first (``has_ambient_headers``).

    Args:
        sdk (OpenAIClientModule): Loaded SDK.
        base_url (str): Explicit Azure or compatible gateway v1 base URL.
        api_key (APIKeySource): API key, or an async bearer token callable the
            SDK awaits before each request attempt.
        api_version (str | None): Optional Azure ``api-version``; absent for gateways.
        timeout_seconds (float): SDK request timeout.
        num_retries (int): SDK retry cap.

    Returns:
        OpenAIClient: Client owning a connection pool for the adapter's lifetime.
    """
    query = None if api_version is None else {_API_VERSION_QUERY: api_version}
    client = sdk.AsyncOpenAI(
        api_key=api_key,
        base_url=base_url,
        timeout=timeout_seconds,
        max_retries=num_retries,
        default_query=query,
    )
    client.organization = None
    client.project = None
    client.admin_api_key = None
    client.webhook_secret = None
    return client


def response_mapping(value: object) -> dict[str, object]:
    """Require a string-keyed provider object or raise ``AIProtocolError``."""
    if not isinstance(value, dict):
        raise AIProtocolError
    result: dict[str, object] = {}
    for key, item in value.items():
        if not isinstance(key, str):
            raise AIProtocolError
        result[key] = item
    return result


def token_count(value: object) -> int:
    """Require a nonnegative integer token count, excluding booleans."""
    if type(value) is not int or value < 0:
        raise AIProtocolError
    return value


def chat_usage(value: object) -> AIUsage:
    """Validate reported chat token counts and their sum."""
    data = response_mapping(value)
    prompt = token_count(data.get("prompt_tokens"))
    completion = token_count(data.get("completion_tokens"))
    total = token_count(data.get("total_tokens"))
    if total != prompt + completion:
        raise AIProtocolError
    return AIUsage(input_tokens=prompt, output_tokens=completion, total_tokens=total)


def _has_non_text_output(message: dict[str, object]) -> bool:
    return (
        message.get("tool_calls") not in (None, [])
        or message.get("function_call") is not None
        or message.get("refusal") is not None
    )


def _text_choice(value: object) -> tuple[str, AIFinishReason]:
    if not isinstance(value, list) or len(value) != 1:
        raise AIProtocolError
    choice = response_mapping(value[0])
    message = response_mapping(choice.get("message"))
    content = message.get("content")
    role = message.get("role")
    non_assistant_text = role != AIRole.ASSISTANT or not isinstance(content, str)
    # Output fields are compared only for an assistant text reply, as before.
    if non_assistant_text or _has_non_text_output(message):
        raise AIProtocolError
    reason = choice.get("finish_reason")
    if reason == AIFinishReason.STOP:
        return content, AIFinishReason.STOP
    if reason == AIFinishReason.LENGTH:
        return content, AIFinishReason.LENGTH
    raise AIProtocolError


def _classify_status(error: Exception) -> AIError | None:
    status = getattr(error, "status_code", None)
    if type(status) is not int:
        return None
    if status in (HTTPStatus.UNAUTHORIZED, HTTPStatus.FORBIDDEN):
        return AIAuthenticationError()
    if (
        status in (HTTPStatus.REQUEST_TIMEOUT, HTTPStatus.TOO_MANY_REQUESTS)
        or status >= HTTPStatus.INTERNAL_SERVER_ERROR
    ):
        return AIUnavailableError()
    return None


def sanitized_tokens(
    provider: AsyncTokenProvider, *, rejected: Callable[[], NoReturn]
) -> Callable[[], Awaitable[str]]:
    """Wrap ``provider`` so failures and blank tokens carry no vendor diagnostics.

    Args:
        provider (AsyncTokenProvider): Caller-owned bearer token source.
        rejected (Callable[[], NoReturn]): Raises the caller's content-free
            authentication error outside any exception handler.

    Returns:
        Callable[[], Awaitable[str]]: Token callable for ``open_client``;
        ``TimeoutError`` propagates unchanged.
    """

    async def token() -> str:
        try:
            value = await provider()
        except TimeoutError:
            raise
        except Exception:  # noqa: BLE001 - token providers can expose credential-bearing vendor diagnostics
            value = None
        if not isinstance(value, str) or not is_nonblank(value):
            rejected()
        return value

    return token


def token_rejected() -> NoReturn:
    """Reject an invalid bearer without passing through provider diagnostics."""
    raise AIAuthenticationError from AIError()


def classify_chat_error(*, sdk: OpenAIClientModule, error: Exception) -> AIError:
    """Translate a chat failure to a safe category without vendor diagnostics."""
    if isinstance(error, AIError):
        return error
    status_failure = _classify_status(error)
    if status_failure is not None:
        return status_failure
    if isinstance(error, (sdk.AuthenticationError, sdk.PermissionDeniedError)):
        return AIAuthenticationError()
    if isinstance(
        error,
        (sdk.BadRequestError, sdk.NotFoundError, sdk.UnprocessableEntityError),
    ):
        return AIConfigurationError()
    if isinstance(
        error,
        (
            TimeoutError,
            sdk.APIConnectionError,
            sdk.RateLimitError,
            sdk.InternalServerError,
            sdk.APIStatusError,
        ),
    ):
        return AIUnavailableError()
    return AIProtocolError()


class OpenAITextGenerator:
    """Text-only chat completions adapter with a cooperative total deadline."""

    def __init__(
        self,
        *,
        config: TextGenerationConfig,
        sdk: OpenAIClientModule,
        tracer: InferenceTracer | None = None,
        token_provider: AsyncTokenProvider | None = None,
    ) -> None:
        """Bind validated configuration and open one client over the injected SDK.

        Args:
            config (TextGenerationConfig): Explicit validated provider settings.
            sdk (OpenAIClientModule): Loaded SDK with the required client/error surface.
            tracer (InferenceTracer | None): Content-free span recorder for each
                call; ``None`` records nothing.
            token_provider (AsyncTokenProvider | None): Caller-owned renewable
                bearer token source, awaited before each SDK request attempt;
                must agree with the configured authentication mode.

        Raises:
            AIConfigurationError: Authentication and provider disagree, no key
                or provider is configured, or ``OPENAI_CUSTOM_HEADERS`` is set.
        """
        validate_token_provider(config=config, token_provider=token_provider)
        api_key: APIKeySource | None = (
            config.api_key
            if token_provider is None
            else sanitized_tokens(token_provider, rejected=token_rejected)
        )
        if api_key is None or has_ambient_headers():
            raise AIConfigurationError
        self._config = config
        self._sdk = sdk
        self._tracer = SilentInferenceTracer() if tracer is None else tracer
        self._client = open_client(
            sdk=sdk,
            base_url=v1_base_url(model=config.model, api_base=config.api_base),
            api_key=api_key,
            api_version=config.api_version,
            timeout_seconds=config.timeout_seconds,
            num_retries=config.num_retries,
        )

    async def close(self) -> None:
        """Release the pool without closing the caller-owned token provider."""
        await self._client.close()

    def _result(self, response: object) -> TextResult:
        if not isinstance(response, SDKResponse):
            raise AIProtocolError
        data = response_mapping(response.model_dump(warnings=False))
        text, finish_reason = _text_choice(data.get("choices"))
        return TextResult(
            text=text,
            finish_reason=finish_reason,
            usage=chat_usage(data.get("usage")),
        )

    async def generate(self, *, request: TextRequest) -> TextResult:
        """Return validated text for ``request`` within a deadline, or a typed error.

        Direct Azure's output cap is sent as ``max_completion_tokens``, which Azure
        accepts for every chat model, including reasoning models that reject
        ``max_tokens``. Gateway mode sends ``max_tokens`` instead and preserves
        the configured job alias and message roles. With Microsoft Entra,
        the SDK awaits a token before each request attempt. Token acquisition
        failures become ``AIAuthenticationError``; token timeouts share the
        inference deadline and become
        ``AIUnavailableError``. SDK failures become ``AIConfigurationError``,
        ``AIAuthenticationError``, ``AIUnavailableError`` (deadline,
        throttling, transport or service) or ``AIProtocolError`` (unexpected
        failure or a malformed, non-text result). Cancellation propagates
        unchanged and is never retried here.
        """
        client = self._client
        token_cap = (
            "max_tokens"
            if is_gateway_model_selector(self._config.model)
            else "max_completion_tokens"
        )
        with self._tracer.span(
            model=self._config.model, max_output_tokens=request.max_output_tokens
        ) as span:
            try:
                async with asyncio.timeout(self._config.timeout_seconds):
                    response = await client.chat.completions.create(
                        model=split_model_selector(self._config.model)[1],
                        messages=[
                            {"role": message.role.value, "content": message.content}
                            for message in request.messages
                        ],
                        **{token_cap: request.max_output_tokens},
                        stream=False,
                        n=1,
                    )
                    result = self._result(response)
            except Exception as error:  # noqa: BLE001 - all SDK exceptions require a content-free boundary
                failure = classify_chat_error(sdk=self._sdk, error=error)
            else:
                span.succeeded(result=result)
                return result
            span.failed(error=failure)
        raise failure from AIError()


# Preserve the documented direct-Azure tracing integration import.
AzureOpenAITextGenerator = OpenAITextGenerator
