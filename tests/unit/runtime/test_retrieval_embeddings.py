import asyncio
from collections.abc import Callable, Sequence
from dataclasses import replace
import math
import sys
import traceback
from types import ModuleType
from typing import Final

import pytest
from tests.unit.runtime.openai_fakes import (
    FakeAPIConnectionError,
    FakeAPITimeoutError,
    FakeAuthenticationError,
    FakeBadRequestError,
    FakeOpenAI,
    FakeRateLimitError,
    FakeResponse,
)

from platform_kit_runtime import retrieval as retrieval_facade
from platform_kit_runtime.ai import AsyncTokenProvider
from platform_kit_runtime.retrieval import (
    AccessScope,
    EmbeddingConfig,
    Passage,
    RetrievalAuthenticationError,
    RetrievalConfigurationError,
    RetrievalDependencyError,
    RetrievalError,
    RetrievalProtocolError,
    RetrievalService,
    RetrievalUnavailableError,
    SearchQuery,
    create_azure_openai_embedder,
)

SENSITIVE: Final[str] = "provider-diagnostic-abc123"
API_KEY: Final[str] = "sk-test-embedding-key-0001"
RESOURCE: Final[str] = "https://resource.openai.azure.com"
V1_BASE: Final[str] = f"{RESOURCE}/openai/v1/"

type Responder = Callable[[list[str]], object]


class ProviderError(Exception):
    def __init__(self, *, status_code: object) -> None:
        super().__init__(SENSITIVE)
        self.status_code = status_code


def reversed_vectors(texts: list[str]) -> object:
    data = [
        {"index": index, "embedding": [float(len(text)), 1]}
        for index, text in enumerate(texts)
    ]
    return FakeResponse(payload={"data": data[::-1]})


def embedding_fake(
    *, respond: Responder = reversed_vectors, failure: Exception | None = None
) -> FakeOpenAI:
    async def create(**kwargs: object) -> object:
        if failure is not None:
            raise failure
        texts = kwargs["input"]
        assert isinstance(texts, list)
        return respond([str(text) for text in texts])

    return FakeOpenAI(embeddings=create)


def install(monkeypatch: pytest.MonkeyPatch, fake: FakeOpenAI) -> None:
    monkeypatch.setitem(sys.modules, "openai", fake.module)


def embed(
    monkeypatch: pytest.MonkeyPatch,
    fake: FakeOpenAI,
    texts: Sequence[str],
    *,
    config: EmbeddingConfig | None = None,
    token_provider: AsyncTokenProvider | None = None,
) -> tuple[tuple[float, ...], ...]:
    install(monkeypatch, fake)
    settings = config or key_config()
    embedder = create_azure_openai_embedder(
        config=settings, token_provider=token_provider
    )
    return asyncio.run(embedder.embed(texts=tuple(texts)))


def key_config() -> EmbeddingConfig:
    return EmbeddingConfig(model="azure/embeddings", api_key=API_KEY, api_base=RESOURCE)


def entra_config(*, timeout_seconds: float = 30) -> EmbeddingConfig:
    return EmbeddingConfig(
        model="openai/embedding-deployment",
        api_base=V1_BASE,
        entra_authentication=True,
        dimensions=2,
        timeout_seconds=timeout_seconds,
    )


def test_request_uses_explicit_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = embedding_fake()
    config = replace(
        key_config(),
        api_base="https://ai.example.net/",
        api_version="preview",
        dimensions=2,
        timeout_seconds=12,
        num_retries=2,
    )
    assert embed(monkeypatch, fake, ["abc", "de"], config=config) == (
        (3.0, 1.0),
        (2.0, 1.0),
    )
    assert fake.clients == [
        {
            "api_key": API_KEY,
            "base_url": "https://ai.example.net/openai/v1/",
            "timeout": 12,
            "max_retries": 2,
            "default_query": {"api-version": "preview"},
        }
    ]
    assert fake.calls == [
        {
            "model": "embeddings",
            "input": ["abc", "de"],
            "encoding_format": "float",
            "dimensions": 2,
        }
    ]
    assert fake.bearers == [API_KEY]


def test_unset_optional_settings_are_not_sent(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = embedding_fake()
    embed(monkeypatch, fake, ["abc"])
    assert set(fake.calls[0]) == {"model", "input", "encoding_format"}
    assert fake.clients[0]["default_query"] is None


def test_missing_endpoint_fails_before_a_client_exists(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake = embedding_fake()
    install(monkeypatch, fake)
    with pytest.raises(RetrievalConfigurationError):
        replace(key_config(), api_base=None)
    assert fake.clients == []


def test_large_inputs_are_batched_in_order(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = embedding_fake()
    texts = ["x" * (n + 1) for n in range(65)]
    vectors = embed(monkeypatch, fake, texts)
    assert [
        len(call["input"]) for call in fake.calls if isinstance(call["input"], list)
    ] == [
        64,
        1,
    ]
    assert [vector[0] for vector in vectors] == [float(n + 1) for n in range(65)]


def test_empty_input_makes_no_call(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = embedding_fake()
    assert embed(monkeypatch, fake, []) == ()
    assert fake.calls == []


def respond_with(*data: object) -> Responder:
    return lambda _texts: FakeResponse(payload={"data": list(data)})


MALFORMED: Final[dict[str, Responder]] = {
    "foreign-type": lambda _texts: {"data": []},
    "dump-not-dict": lambda _texts: FakeResponse(payload=[]),
    "data-not-list": lambda _texts: FakeResponse(payload={"data": None}),
    "too-few": respond_with(),
    "too-many": respond_with(
        {"index": 0, "embedding": [1.0]}, {"index": 1, "embedding": [1.0]}
    ),
    "bool-index": respond_with({"index": True, "embedding": [1.0]}),
    "wrong-index": respond_with({"index": 1, "embedding": [1.0]}),
    "empty-vector": respond_with({"index": 0, "embedding": []}),
    "tuple-vector": respond_with({"index": 0, "embedding": (1.0,)}),
    "nan": respond_with({"index": 0, "embedding": [math.nan]}),
    "bool-value": respond_with({"index": 0, "embedding": [True]}),
    "text-value": respond_with({"index": 0, "embedding": ["1"]}),
    "entry-not-dict": respond_with([0, [1.0]]),
}


@pytest.mark.parametrize("respond", list(MALFORMED.values()), ids=list(MALFORMED))
def test_malformed_responses_raise_protocol_errors(
    monkeypatch: pytest.MonkeyPatch, respond: Responder
) -> None:
    with pytest.raises(RetrievalProtocolError):
        embed(monkeypatch, embedding_fake(respond=respond), ["text"])


def test_vector_sizes_must_be_consistent(monkeypatch: pytest.MonkeyPatch) -> None:
    uneven = respond_with(
        {"index": 0, "embedding": [1.0]}, {"index": 1, "embedding": [1.0, 2.0]}
    )
    with pytest.raises(RetrievalProtocolError):
        embed(monkeypatch, embedding_fake(respond=uneven), ["a", "b"])
    config = replace(key_config(), dimensions=3)
    with pytest.raises(RetrievalProtocolError):
        embed(monkeypatch, embedding_fake(), ["a"], config=config)


@pytest.mark.parametrize(
    ("failure", "expected"),
    [
        (ProviderError(status_code=401), RetrievalAuthenticationError),
        (ProviderError(status_code=403), RetrievalAuthenticationError),
        (ProviderError(status_code=429), RetrievalUnavailableError),
        (ProviderError(status_code=500), RetrievalUnavailableError),
        (ProviderError(status_code=400), RetrievalConfigurationError),
        (ProviderError(status_code=404), RetrievalConfigurationError),
        (ProviderError(status_code=True), RetrievalProtocolError),
        (TimeoutError(SENSITIVE), RetrievalUnavailableError),
        (FakeAPIConnectionError(SENSITIVE), RetrievalUnavailableError),
        (FakeAPITimeoutError(SENSITIVE), RetrievalUnavailableError),
        (FakeRateLimitError(SENSITIVE, status_code=429), RetrievalUnavailableError),
        (
            FakeAuthenticationError(SENSITIVE, status_code=401),
            RetrievalAuthenticationError,
        ),
        (FakeBadRequestError(SENSITIVE, status_code=400), RetrievalConfigurationError),
        (RuntimeError(SENSITIVE), RetrievalProtocolError),
    ],
)
def test_provider_failures_are_typed_and_sanitized(
    monkeypatch: pytest.MonkeyPatch, failure: Exception, expected: type[RetrievalError]
) -> None:
    with pytest.raises(expected) as caught:
        embed(monkeypatch, embedding_fake(failure=failure), ["text"])
    error = caught.value
    assert type(error) is expected
    assert type(error.__cause__) is RetrievalError
    assert error.__context__ is None
    rendered = "".join(traceback.format_exception(error))
    assert SENSITIVE not in rendered
    assert API_KEY not in rendered


def test_deadline_is_enforced_per_call(monkeypatch: pytest.MonkeyPatch) -> None:
    async def slow(**kwargs: object) -> object:
        await asyncio.sleep(10)
        return None

    config = replace(key_config(), timeout_seconds=0.01)
    with pytest.raises(RetrievalUnavailableError):
        embed(monkeypatch, FakeOpenAI(embeddings=slow), ["text"], config=config)


def test_missing_or_incompatible_sdk_is_a_dependency_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    config = key_config()
    monkeypatch.setitem(sys.modules, "openai", None)
    with pytest.raises(RetrievalDependencyError) as caught:
        create_azure_openai_embedder(config=config)
    assert type(caught.value.__cause__) is RetrievalError
    assert caught.value.__context__ is None

    monkeypatch.setitem(sys.modules, "openai", ModuleType("openai"))
    with pytest.raises(RetrievalDependencyError):
        create_azure_openai_embedder(config=config)


def test_entra_mode_sends_a_renewed_token_per_call_without_key_or_version(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    tokens = iter(("synthetic-first-token", "synthetic-renewed-token"))

    async def token_provider() -> str:
        return next(tokens)

    fake = embedding_fake(
        respond=lambda texts: FakeResponse(
            payload={
                "data": [
                    {"index": index, "embedding": [1.0, 2.0]}
                    for index in range(len(texts))
                ]
            }
        )
    )
    texts = ["x"] * 65
    vectors = embed(
        monkeypatch, fake, texts, config=entra_config(), token_provider=token_provider
    )
    assert len(vectors) == 65
    assert fake.bearers == ["synthetic-first-token", "synthetic-renewed-token"]
    [client] = fake.clients
    assert client["base_url"] == V1_BASE
    assert client["default_query"] is None
    assert callable(client["api_key"])
    for call in fake.calls:
        assert call["model"] == "embedding-deployment"
        assert call["dimensions"] == 2


@pytest.mark.parametrize("entra", [True, False])
def test_token_provider_and_auth_mode_must_match(
    monkeypatch: pytest.MonkeyPatch, *, entra: bool
) -> None:
    async def token_provider() -> str:
        return SENSITIVE

    # Configuration is rejected before the optional SDK is loaded.
    monkeypatch.setitem(sys.modules, "openai", None)
    with pytest.raises(RetrievalConfigurationError) as caught:
        create_azure_openai_embedder(
            config=entra_config() if entra else key_config(),
            token_provider=None if entra else token_provider,
        )
    assert SENSITIVE not in "".join(traceback.format_exception(caught.value))


def test_token_provider_must_be_callable(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(sys.modules, "openai", None)
    # The untyped lookup models a dynamically wired caller passing a plain token.
    factory = vars(retrieval_facade)["create_azure_openai_embedder"]
    with pytest.raises(RetrievalConfigurationError) as caught:
        factory(config=entra_config(), token_provider=SENSITIVE)
    assert SENSITIVE not in "".join(traceback.format_exception(caught.value))


class RecordingRetriever:
    def __init__(self) -> None:
        self.calls: list[tuple[SearchQuery, tuple[float, ...]]] = []

    async def search(
        self, *, query: SearchQuery, vector: tuple[float, ...]
    ) -> tuple[Passage, ...]:
        self.calls.append((query, vector))
        return ()


@pytest.mark.parametrize(
    "failure", ["exception", "empty", "blank", "newline", "timeout"]
)
def test_token_failures_are_typed_sanitized_and_logged_once(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture, failure: str
) -> None:
    async def token_provider() -> str:
        if failure == "exception":
            raise RuntimeError(SENSITIVE)
        if failure == "timeout":
            raise TimeoutError(SENSITIVE)
        return {"empty": "", "blank": "  ", "newline": f"{SENSITIVE}\n"}[failure]

    fake = embedding_fake()
    install(monkeypatch, fake)
    retriever = RecordingRetriever()
    service = RetrievalService(
        embedder=create_azure_openai_embedder(
            config=entra_config(), token_provider=token_provider
        ),
        retriever=retriever,
    )
    query = SearchQuery(text="refund policy", scope=AccessScope(public=True))
    expected = (
        RetrievalUnavailableError
        if failure == "timeout"
        else RetrievalAuthenticationError
    )
    with pytest.raises(expected) as caught:
        asyncio.run(service.retrieve(query=query))
    assert fake.calls == []
    assert retriever.calls == []
    assert type(caught.value) is expected
    assert type(caught.value.__cause__) is RetrievalError
    assert caught.value.__context__ is None
    assert SENSITIVE not in "".join(traceback.format_exception(caught.value))
    assert SENSITIVE not in caplog.text
    assert len(caplog.records) == 1
    assert vars(caplog.records[0])["retrieval_failure"] == caught.value.code


@pytest.mark.parametrize("cancel", [True, False])
def test_token_acquisition_shares_deadline_and_cancellation(
    monkeypatch: pytest.MonkeyPatch, *, cancel: bool
) -> None:
    finished: list[bool] = []

    async def token_provider() -> str:
        try:
            await asyncio.Event().wait()
        finally:
            finished.append(True)
        return "unreachable"

    fake = embedding_fake()
    install(monkeypatch, fake)
    embedder = create_azure_openai_embedder(
        config=entra_config(timeout_seconds=0.01), token_provider=token_provider
    )

    async def scenario() -> None:
        task = asyncio.create_task(embedder.embed(texts=("text",)))
        if cancel:
            await asyncio.sleep(0)
            task.cancel()
        expected = asyncio.CancelledError if cancel else RetrievalUnavailableError
        with pytest.raises(expected):
            await task

    asyncio.run(scenario())
    assert finished == [True]
    assert fake.calls == []
