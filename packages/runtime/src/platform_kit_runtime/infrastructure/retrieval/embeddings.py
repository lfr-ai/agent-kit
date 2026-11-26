"""Opt-in Azure OpenAI v1 embedding adapter with strict response validation."""

import asyncio
from collections.abc import Sequence
from itertools import batched
from math import isfinite
from typing import NoReturn

from platform_kit_runtime.core.ai import AsyncTokenProvider
from platform_kit_runtime.core.retrieval.models import (
    EmbeddingConfig,
    RetrievalAuthenticationError,
    RetrievalConfigurationError,
    RetrievalError,
    RetrievalProtocolError,
)
from platform_kit_runtime.core.validation import split_model_selector
from platform_kit_runtime.infrastructure.azure_openai import (
    APIKeySource,
    OpenAIClient,
    OpenAIClientModule,
    SDKResponse,
    has_ambient_headers,
    open_client,
    sanitized_tokens,
    v1_base_url,
)
from platform_kit_runtime.infrastructure.retrieval.failures import (
    FailureKind,
    classify_status,
    retrieval_failure,
)

# Conservative request size accepted by the common embedding providers.
_BATCH_SIZE = 64
_ENCODING_FORMAT = "float"


def _token_rejected() -> NoReturn:
    raise RetrievalAuthenticationError from RetrievalError()


def _vector(value: object) -> tuple[float, ...]:
    if not isinstance(value, list) or not value:
        raise RetrievalProtocolError
    numbers = tuple(value)
    for number in numbers:
        if isinstance(number, bool) or not isinstance(number, int | float):
            raise RetrievalProtocolError
        if not isfinite(number):
            raise RetrievalProtocolError
    return tuple(float(number) for number in numbers)


def _entry(value: object) -> tuple[int, tuple[float, ...]]:
    if not isinstance(value, dict):
        raise RetrievalProtocolError
    index = value.get("index")
    if type(index) is not int:
        raise RetrievalProtocolError
    return index, _vector(value.get("embedding"))


class AzureOpenAIEmbedder:
    """``Embedder`` over the Azure OpenAI v1 API with batching and a per-call deadline."""

    def __init__(
        self,
        *,
        config: EmbeddingConfig,
        sdk: OpenAIClientModule,
        token_provider: AsyncTokenProvider | None = None,
    ) -> None:
        """Bind validated settings and open one client over the injected SDK.

        Args:
            config (EmbeddingConfig): Explicit validated provider settings.
            sdk (OpenAIClientModule): Loaded SDK with the client and error surface.
            token_provider (AsyncTokenProvider | None): Caller-owned renewable
                Microsoft Entra bearer token source, awaited before each SDK
                request attempt; validated against the configuration by the
                composition root.

        Raises:
            RetrievalConfigurationError: No API key or token provider is
                configured, or ``OPENAI_CUSTOM_HEADERS`` is set.
        """
        api_key: APIKeySource | None = (
            config.api_key
            if token_provider is None
            else sanitized_tokens(token_provider, rejected=_token_rejected)
        )
        if api_key is None or has_ambient_headers():
            raise RetrievalConfigurationError
        self._config = config
        self._sdk = sdk
        self._client = open_client(
            sdk=sdk,
            base_url=v1_base_url(model=config.model, api_base=config.api_base),
            api_key=api_key,
            api_version=config.api_version,
            timeout_seconds=config.timeout_seconds,
            num_retries=config.num_retries,
        )

    def _classify(self, error: Exception) -> FailureKind:
        if isinstance(error, RetrievalAuthenticationError):
            return FailureKind.AUTHENTICATION
        if isinstance(error, (TimeoutError, self._sdk.APIConnectionError)):
            return FailureKind.UNAVAILABLE
        return classify_status(getattr(error, "status_code", None))

    def _vectors(self, response: object, *, count: int) -> list[tuple[float, ...]]:
        if not isinstance(response, SDKResponse):
            raise RetrievalProtocolError
        dumped = response.model_dump()
        data = dumped.get("data") if isinstance(dumped, dict) else None
        if not isinstance(data, list) or len(data) != count:
            raise RetrievalProtocolError
        entries = sorted(map(_entry, data), key=lambda entry: entry[0])
        if [index for index, _ in entries] != list(range(count)):
            raise RetrievalProtocolError
        return [vector for _, vector in entries]

    async def _create(self, client: OpenAIClient, texts: Sequence[str]) -> object:
        dimensions = self._config.dimensions
        optional = {} if dimensions is None else {"dimensions": dimensions}
        return await client.embeddings.create(
            model=split_model_selector(self._config.model)[1],
            input=list(texts),
            encoding_format=_ENCODING_FORMAT,
            **optional,
        )

    async def _batch(self, texts: Sequence[str]) -> list[tuple[float, ...]]:
        client = self._client
        try:
            async with asyncio.timeout(self._config.timeout_seconds):
                response = await self._create(client, texts)
            vectors = self._vectors(response, count=len(texts))
        except Exception as error:  # noqa: BLE001 - all SDK exceptions require a content-free boundary
            kind = self._classify(error)
        else:
            return vectors
        raise retrieval_failure(kind) from RetrievalError()

    async def embed(self, *, texts: Sequence[str]) -> tuple[tuple[float, ...], ...]:
        """Return one finite vector per text in order; empty input makes no call.

        With Microsoft Entra, a token is requested before each SDK request
        attempt within the call's deadline and sent as a bearer token. Token
        acquisition failures raise ``RetrievalAuthenticationError``; token and
        call timeouts raise ``RetrievalUnavailableError``. Provider failures
        raise typed ``RetrievalError`` subclasses without provider messages;
        malformed or inconsistent vectors raise ``RetrievalProtocolError``.
        Cancellation propagates unchanged.
        """
        vectors: list[tuple[float, ...]] = []
        for batch in batched(texts, _BATCH_SIZE, strict=False):
            vectors.extend(await self._batch(batch))
        sizes = {len(vector) for vector in vectors}
        expected = self._config.dimensions
        if len(sizes) > 1 or (expected is not None and sizes - {expected}):
            raise RetrievalProtocolError
        return tuple(vectors)
