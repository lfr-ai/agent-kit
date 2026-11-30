import asyncio
from collections.abc import Iterator
from dataclasses import replace
import importlib
import importlib.util
import json
import logging
import socket
import traceback
from types import ModuleType
from typing import Final

import httpx
import pytest

from platform_kit_runtime.ai import (
    AIAuthenticationError,
    AIConfigurationError,
    AIError,
    AIFinishReason,
    AIMessage,
    AIRole,
    AIUnavailableError,
    AIUsage,
    TextGenerationConfig,
    TextRequest,
    create_text_generator,
)
from platform_kit_runtime.infrastructure.azure_openai import load_openai
from platform_kit_runtime.retrieval import (
    EmbeddingConfig,
    RetrievalAuthenticationError,
    RetrievalConfigurationError,
    RetrievalError,
    RetrievalUnavailableError,
    create_azure_openai_embedder,
)

SENSITIVE_VALUE: Final[str] = "synthetic-private-provider-diagnostic"
PROMPT: Final[str] = "synthetic-private-prompt"
API_KEY: Final[str] = "synthetic-private-api-key"
SYSTEM_PROMPT: Final[str] = "synthetic system instruction"
GATEWAY_BASE: Final[str] = "https://provider.invalid/team-a/v1"
# The released SDK logs request options, including prompts, at DEBUG; never keys.
_SDK_REQUEST_LOGGER = "openai._base_client"
# These wire-contract tests include cold SDK initialization, not deadline behavior.
_SDK_WIRE_TIMEOUT_SECONDS = 120


class MockWire:
    """Routes every released-SDK client through one offline httpx transport."""

    def __init__(self, *, sdk: ModuleType, runner: asyncio.Runner) -> None:
        create = vars(sdk)["AsyncOpenAI"]
        assert callable(create)
        self.requests: list[httpx.Request] = []
        self.responses: list[httpx.Response] = []
        self.failure: Exception | None = None
        self._runner = runner
        self._clients: list[httpx.AsyncClient] = []
        self._create = create

    def respond(self, status: int, payload: dict[str, object]) -> None:
        self.responses.append(
            httpx.Response(status, json=payload, headers={"retry-after-ms": "1"})
        )

    def _handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if self.failure is not None:
            raise self.failure
        return self.responses.pop(0)

    def client(self, **options: object) -> object:
        http = httpx.AsyncClient(transport=httpx.MockTransport(self._handle))
        self._clients.append(http)
        return self._create(**options, http_client=http)

    def close(self) -> None:
        for http in self._clients:
            self._runner.run(http.aclose())

    def sent(self) -> list[tuple[httpx.Request, object]]:
        return [(request, json.loads(request.content)) for request in self.requests]


@pytest.fixture
def sdk_runner() -> Iterator[asyncio.Runner]:
    with asyncio.Runner() as runner:
        yield runner


@pytest.fixture
def wire(
    monkeypatch: pytest.MonkeyPatch, sdk_runner: asyncio.Runner
) -> Iterator[MockWire]:
    if importlib.util.find_spec("openai") is None:
        pytest.skip("parent-managed optional AI dependency is not installed")

    def no_network(*args: object, **kwargs: object) -> object:
        pytest.fail("AI contract tests must not access the network")

    sdk = importlib.import_module("openai")
    mock = MockWire(sdk=sdk, runner=sdk_runner)
    monkeypatch.setattr(socket.socket, "connect", no_network)
    monkeypatch.setattr(socket.socket, "connect_ex", no_network)
    monkeypatch.setattr(socket, "getaddrinfo", no_network)
    monkeypatch.setattr(sdk, "AsyncOpenAI", mock.client)
    yield mock
    mock.close()


def _capture_sdk_debug(caplog: pytest.LogCaptureFixture) -> None:
    for name in ("openai", "httpx", "httpcore"):
        caplog.set_level(logging.DEBUG, logger=name)


def _chat_payload(*, status: int) -> dict[str, object]:
    if status == 200:
        return {
            "id": "offline-response",
            "object": "chat.completion",
            "created": 1,
            "model": "gpt-4o-mini",
            "choices": [
                {
                    "index": 0,
                    "finish_reason": "stop",
                    "message": {"role": "assistant", "content": "synthetic answer"},
                }
            ],
            "usage": {"prompt_tokens": 1, "completion_tokens": 2, "total_tokens": 3},
        }
    return {"error": {"message": SENSITIVE_VALUE, "type": "invalid_request_error"}}


def _request() -> TextRequest:
    return TextRequest(
        messages=(
            AIMessage(role=AIRole.SYSTEM, content=SYSTEM_PROMPT),
            AIMessage(role=AIRole.USER, content=PROMPT),
        )
    )


def _generate(
    *, runner: asyncio.Runner, config: TextGenerationConfig, error: type[AIError] | None
) -> None:
    generator = create_text_generator(config=config)
    if error is None:
        result = runner.run(generator.generate(request=_request()))
        assert result.text == "synthetic answer"
        assert result.usage.total_tokens == 3
        assert result.usage == AIUsage(input_tokens=1, output_tokens=2, total_tokens=3)
        assert result.finish_reason is AIFinishReason.STOP
        return
    with pytest.raises(error) as caught:
        runner.run(generator.generate(request=_request()))
    formatted = "".join(traceback.format_exception(caught.value))
    assert SENSITIVE_VALUE not in formatted
    assert PROMPT not in formatted
    assert API_KEY not in formatted
    assert caught.value.__context__ is None


def test_released_sdk_satisfies_the_adapter_surface() -> None:
    if importlib.util.find_spec("openai") is None:
        pytest.skip("parent-managed optional AI dependency is not installed")
    assert load_openai() is not None


@pytest.mark.parametrize(
    ("model", "api_base", "api_version"),
    [
        ("openai/gpt-4o-mini", "https://provider.invalid/openai/v1/", None),
        ("azure/gpt-4o-mini", "https://provider.invalid", "preview"),
        ("azure_ai/gpt-4o-mini", "https://provider.invalid/", "latest"),
        pytest.param("gateway/review-job", GATEWAY_BASE, None, id="gateway"),
    ],
)
@pytest.mark.parametrize(
    ("status", "error_type"),
    [
        (200, None),
        (400, AIConfigurationError),
        (401, AIAuthenticationError),
        (403, AIAuthenticationError),
        (404, AIConfigurationError),
        (422, AIConfigurationError),
        (429, AIUnavailableError),
        (503, AIUnavailableError),
    ],
)
def test_every_route_calls_chat_completions_on_the_v1_api(
    wire: MockWire,
    sdk_runner: asyncio.Runner,
    caplog: pytest.LogCaptureFixture,
    model: str,
    api_base: str,
    api_version: str | None,
    status: int,
    error_type: type[AIError] | None,
) -> None:
    _capture_sdk_debug(caplog)
    wire.respond(status, _chat_payload(status=status))
    config = TextGenerationConfig(
        model=model,
        api_key=API_KEY,
        api_base=api_base,
        api_version=api_version,
        timeout_seconds=_SDK_WIRE_TIMEOUT_SECONDS,
    )

    _generate(runner=sdk_runner, config=config, error=error_type)

    [(request, body)] = wire.sent()
    url, headers = request.url, request.headers
    assert url.host == "provider.invalid"
    gateway = model == "gateway/review-job"
    assert url.path == (
        "/team-a/v1/chat/completions" if gateway else "/openai/v1/chat/completions"
    )
    assert url.scheme == "https"
    assert dict(url.params) == (
        {} if api_version is None else {"api-version": api_version}
    )
    assert headers["authorization"] == "Bearer " + API_KEY
    assert "api-key" not in headers
    assert body == {
        "model": "review-job" if gateway else "gpt-4o-mini",
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": PROMPT},
        ],
        "max_tokens" if gateway else "max_completion_tokens": 1024,
        "n": 1,
        "stream": False,
    }
    assert isinstance(body, dict)
    assert ("max_completion_tokens" if gateway else "max_tokens") not in body
    assert SENSITIVE_VALUE not in caplog.text
    assert API_KEY not in caplog.text
    prompt_loggers = {
        record.name for record in caplog.records if PROMPT in record.getMessage()
    }
    assert prompt_loggers == {_SDK_REQUEST_LOGGER}


@pytest.mark.parametrize(
    "overrides",
    [
        pytest.param({"model": "gateway/"}, id="empty-alias"),
        pytest.param({"model": "gateway/ "}, id="blank-alias"),
        pytest.param({"model": "gateway/line\nbreak"}, id="nonprintable-alias"),
        pytest.param({"api_key": None}, id="missing-virtual-key"),
        pytest.param({"api_key": ""}, id="empty-virtual-key"),
        pytest.param({"api_key": " "}, id="blank-virtual-key"),
        pytest.param({"api_base": None}, id="missing-base"),
        pytest.param({"api_base": "https://provider.invalid"}, id="missing-v1-path"),
        pytest.param({"api_base": "https://provider.invalid/v10"}, id="wrong-path"),
        pytest.param(
            {"api_base": f"{GATEWAY_BASE}/chat/completions"}, id="operation-not-base"
        ),
        pytest.param({"api_base": "http://localhost:4000"}, id="loopback-missing-v1"),
        pytest.param({"api_base": "http://provider.invalid/v1"}, id="nonloopback-http"),
        pytest.param({"api_base": f"{GATEWAY_BASE}?key=synthetic-secret"}, id="query"),
        pytest.param({"api_base": f"{GATEWAY_BASE}?"}, id="empty-query"),
        pytest.param({"api_base": f"{GATEWAY_BASE}#secret"}, id="fragment"),
        pytest.param({"api_base": f"{GATEWAY_BASE}#"}, id="empty-fragment"),
        pytest.param(
            {"api_base": "https://user:synthetic-secret@provider.invalid/v1"},
            id="url-credentials",
        ),
        pytest.param({"api_version": "preview"}, id="preview-version"),
        pytest.param({"api_version": "latest"}, id="latest-version"),
        pytest.param({"api_version": "2024-10-21"}, id="dated-version"),
        pytest.param({"api_version": ""}, id="empty-version"),
        pytest.param({"entra_authentication": True}, id="entra-with-key"),
        pytest.param(
            {"entra_authentication": True, "api_key": None}, id="keyless-entra"
        ),
    ],
)
def test_gateway_rejects_invalid_settings_before_request(
    wire: MockWire, overrides: dict[str, object]
) -> None:
    config = TextGenerationConfig(
        model="openai/review-job",
        api_key=API_KEY,
        api_base="https://provider.invalid/openai/v1/",
    )
    with pytest.raises(AIConfigurationError) as caught:
        replace(
            config,
            **{
                "model": "gateway/review-job",
                "api_base": GATEWAY_BASE,
                **overrides,
            },
        )

    assert str(caught.value) == "AI configuration is invalid."
    assert caught.value.__context__ is None
    assert not wire.requests, "Invalid gateway settings must fail before dispatch"


def test_gateway_rejects_token_provider_before_request(wire: MockWire) -> None:
    async def token_provider() -> str:
        pytest.fail("Gateway mode must never acquire an Entra token")

    config = TextGenerationConfig(
        model="gateway/review-job", api_key=API_KEY, api_base=GATEWAY_BASE
    )
    with pytest.raises(AIConfigurationError) as caught:
        create_text_generator(config=config, token_provider=token_provider)

    assert str(caught.value) == "AI configuration is invalid."
    assert not wire.requests


def test_gateway_does_not_enable_gateway_embeddings(wire: MockWire) -> None:
    with pytest.raises(RetrievalConfigurationError):
        EmbeddingConfig(
            model="gateway/embedding-job", api_key=API_KEY, api_base=GATEWAY_BASE
        )

    assert not wire.requests


@pytest.mark.parametrize(
    ("model", "api_base"),
    [
        ("openai/gpt-4o-mini", "https://provider.invalid/openai/v1/"),
        pytest.param("gateway/review-job", GATEWAY_BASE, id="gateway"),
    ],
)
def test_transport_failures_are_unavailable(
    wire: MockWire, sdk_runner: asyncio.Runner, model: str, api_base: str
) -> None:
    wire.failure = httpx.ConnectError(SENSITIVE_VALUE)
    _generate(
        runner=sdk_runner,
        config=TextGenerationConfig(
            model=model,
            api_key=SENSITIVE_VALUE,
            api_base=api_base,
            timeout_seconds=_SDK_WIRE_TIMEOUT_SECONDS,
        ),
        error=AIUnavailableError,
    )
    assert len(wire.requests) == 1


@pytest.mark.parametrize(
    ("model", "api_base"),
    [
        ("openai/gpt-4o-mini", "https://provider.invalid/openai/v1/"),
        pytest.param("gateway/review-job", GATEWAY_BASE, id="gateway"),
    ],
)
def test_read_timeouts_are_unavailable(
    wire: MockWire, sdk_runner: asyncio.Runner, model: str, api_base: str
) -> None:
    wire.failure = httpx.ReadTimeout(SENSITIVE_VALUE)
    _generate(
        runner=sdk_runner,
        config=TextGenerationConfig(
            model=model,
            api_key=SENSITIVE_VALUE,
            api_base=api_base,
            timeout_seconds=_SDK_WIRE_TIMEOUT_SECONDS,
        ),
        error=AIUnavailableError,
    )
    assert len(wire.requests) == 1


@pytest.mark.parametrize(
    ("model", "api_base"),
    [
        ("openai/gpt-4o-mini", "https://provider.invalid/openai/v1/"),
        pytest.param("gateway/review-job", GATEWAY_BASE, id="gateway"),
    ],
)
def test_ambient_openai_settings_never_reach_the_wire(
    wire: MockWire,
    sdk_runner: asyncio.Runner,
    monkeypatch: pytest.MonkeyPatch,
    model: str,
    api_base: str,
) -> None:
    for name in ("OPENAI_ORG_ID", "OPENAI_PROJECT_ID", "OPENAI_ADMIN_KEY"):
        monkeypatch.setenv(name, SENSITIVE_VALUE)
    monkeypatch.setenv("OPENAI_API_KEY", "synthetic-ambient-key")
    monkeypatch.setenv("OPENAI_BASE_URL", "https://ambient.invalid/v1/")
    wire.respond(200, _chat_payload(status=200))
    wire.respond(200, _embedding_payload())
    _generate(
        runner=sdk_runner,
        config=TextGenerationConfig(
            model=model,
            api_key="synthetic-configured-key",
            api_base=api_base,
            timeout_seconds=_SDK_WIRE_TIMEOUT_SECONDS,
        ),
        error=None,
    )
    embedder = create_azure_openai_embedder(
        config=EmbeddingConfig(
            model="openai/embedding-deployment",
            api_key="synthetic-configured-key",
            api_base="https://provider.invalid/openai/v1/",
            timeout_seconds=_SDK_WIRE_TIMEOUT_SECONDS,
        )
    )
    assert sdk_runner.run(embedder.embed(texts=("text",))) == ((0.5, 0.25),)

    assert len(wire.requests) == 2
    assert wire.requests[0].url.path == (
        "/team-a/v1/chat/completions"
        if model == "gateway/review-job"
        else "/openai/v1/chat/completions"
    )
    assert wire.requests[1].url.path == "/openai/v1/embeddings"
    for request in wire.requests:
        assert request.url.host == "provider.invalid"
        assert request.headers["authorization"] == "Bearer synthetic-configured-key"
        assert SENSITIVE_VALUE not in str(request.headers)
        assert "openai-organization" not in request.headers
        assert "openai-project" not in request.headers


@pytest.mark.parametrize(
    ("model", "api_base"),
    [
        ("openai/gpt-4o-mini", "https://provider.invalid/openai/v1/"),
        pytest.param("gateway/review-job", GATEWAY_BASE, id="gateway"),
    ],
)
def test_ambient_custom_headers_fail_closed(
    wire: MockWire, monkeypatch: pytest.MonkeyPatch, model: str, api_base: str
) -> None:
    monkeypatch.setenv("OPENAI_CUSTOM_HEADERS", "Authorization: Bearer ambient")
    with pytest.raises(AIConfigurationError):
        create_text_generator(
            config=TextGenerationConfig(
                model=model,
                api_key=SENSITIVE_VALUE,
                api_base=api_base,
            )
        )
    with pytest.raises(RetrievalConfigurationError):
        create_azure_openai_embedder(
            config=EmbeddingConfig(
                model="openai/embedding-deployment",
                api_key=SENSITIVE_VALUE,
                api_base="https://provider.invalid/openai/v1/",
            )
        )
    assert not wire.requests


def test_gateway_and_direct_concurrent_clients_isolate_credentials(
    wire: MockWire, sdk_runner: asyncio.Runner
) -> None:
    configs = (
        TextGenerationConfig(
            model="gateway/future-reviewed-job",
            api_key="synthetic-first-virtual-key",
            api_base=GATEWAY_BASE,
        ),
        TextGenerationConfig(
            model="gateway/another-job",
            api_key="synthetic-second-virtual-key",
            api_base="https://second.invalid/prefix/v1/",
        ),
        TextGenerationConfig(
            model="openai/direct-deployment",
            api_key="synthetic-direct-key",
            api_base="https://azure.invalid/openai/v1/",
        ),
    )
    for _ in configs:
        wire.respond(200, _chat_payload(status=200))
    generators = [create_text_generator(config=config) for config in configs]

    async def scenario() -> None:
        results = await asyncio.gather(
            *(generator.generate(request=_request()) for generator in generators)
        )
        assert all(result.text == "synthetic answer" for result in results)

    sdk_runner.run(scenario())
    sent = {request.url.host: request for request in wire.requests}
    assert len(sent) == len(configs)
    for config in configs:
        request = sent[httpx.URL(config.api_base).host]
        assert request.headers["authorization"] == f"Bearer {config.api_key}"
        body = json.loads(request.content)
        assert body["model"] == config.model.partition("/")[2]


def test_a_token_failure_on_retry_is_an_authentication_error(
    wire: MockWire, sdk_runner: asyncio.Runner
) -> None:
    issued = iter(("synthetic-initial-token",))

    async def token_provider() -> str:
        try:
            return next(issued)
        except StopIteration:
            raise RuntimeError(SENSITIVE_VALUE) from None

    wire.respond(503, _chat_payload(status=503))
    generator = create_text_generator(
        config=TextGenerationConfig(
            model="openai/deployment",
            api_base="https://v1-provider.invalid/openai/v1/",
            entra_authentication=True,
            num_retries=1,
            timeout_seconds=_SDK_WIRE_TIMEOUT_SECONDS,
        ),
        token_provider=token_provider,
    )
    with pytest.raises(AIAuthenticationError) as caught:
        sdk_runner.run(generator.generate(request=_request()))
    assert SENSITIVE_VALUE not in "".join(traceback.format_exception(caught.value))
    assert len(wire.requests) == 1


def test_retries_renew_the_entra_token_for_each_attempt(
    wire: MockWire, sdk_runner: asyncio.Runner, caplog: pytest.LogCaptureFixture
) -> None:
    _capture_sdk_debug(caplog)
    tokens = ("synthetic-initial-token", "synthetic-retry-token", "synthetic-next")
    issued = iter(tokens)

    async def token_provider() -> str:
        return next(issued)

    wire.respond(503, _chat_payload(status=503))
    wire.respond(200, _chat_payload(status=200))
    wire.respond(200, _chat_payload(status=200))
    generator = create_text_generator(
        config=TextGenerationConfig(
            model="openai/deployment",
            api_base="https://v1-provider.invalid/openai/v1/",
            entra_authentication=True,
            num_retries=1,
            timeout_seconds=_SDK_WIRE_TIMEOUT_SECONDS,
        ),
        token_provider=token_provider,
    )
    for _ in range(2):
        result = sdk_runner.run(generator.generate(request=_request()))
        assert result.text == "synthetic answer"

    sent = wire.sent()
    assert len(sent) == len(tokens)
    for (request, body), token in zip(sent, tokens, strict=True):
        url, headers = request.url, request.headers
        assert url.path == "/openai/v1/chat/completions"
        assert not url.query
        assert headers["authorization"] == "Bearer " + token
        assert "api-key" not in headers
        assert isinstance(body, dict)
        assert body["model"] == "deployment"
        assert token not in caplog.text


def _embedding_payload() -> dict[str, object]:
    return {
        "object": "list",
        "data": [{"object": "embedding", "index": 0, "embedding": [0.5, 0.25]}],
        "model": "embedding-deployment",
        "usage": {"prompt_tokens": 1, "total_tokens": 1},
    }


def test_v1_embeddings_use_renewed_bearer_tokens_without_key_header(
    wire: MockWire, sdk_runner: asyncio.Runner, caplog: pytest.LogCaptureFixture
) -> None:
    _capture_sdk_debug(caplog)
    tokens = ("synthetic-embedding-token", "synthetic-renewed-embedding-token")
    issued = iter(tokens)
    texts = ("first passage", "second passage")

    async def token_provider() -> str:
        return next(issued)

    embedder = create_azure_openai_embedder(
        config=EmbeddingConfig(
            model="openai/embedding-deployment",
            api_base="https://v1-embeddings.invalid/openai/v1/",
            entra_authentication=True,
            dimensions=2,
            timeout_seconds=_SDK_WIRE_TIMEOUT_SECONDS,
        ),
        token_provider=token_provider,
    )
    for text in texts:
        wire.respond(200, _embedding_payload())
        assert sdk_runner.run(embedder.embed(texts=(text,))) == ((0.5, 0.25),)

    sent = wire.sent()
    assert len(sent) == len(tokens)
    for (request, body), token, text in zip(sent, tokens, texts, strict=True):
        url, headers = request.url, request.headers
        assert url.path == "/openai/v1/embeddings"
        assert not url.query
        assert headers["authorization"] == "Bearer " + token
        assert "api-key" not in headers
        assert body == {
            "model": "embedding-deployment",
            "input": [text],
            "encoding_format": "float",
            "dimensions": 2,
        }
        assert token not in caplog.text


@pytest.mark.parametrize(
    ("status", "failure", "error_type"),
    [
        (400, None, RetrievalConfigurationError),
        (401, None, RetrievalAuthenticationError),
        (429, None, RetrievalUnavailableError),
        (None, httpx.ConnectError(SENSITIVE_VALUE), RetrievalUnavailableError),
        (None, httpx.ReadTimeout(SENSITIVE_VALUE), RetrievalUnavailableError),
    ],
)
def test_embedding_failures_map_to_content_free_errors(
    wire: MockWire,
    sdk_runner: asyncio.Runner,
    status: int | None,
    failure: Exception | None,
    error_type: type[RetrievalError],
) -> None:
    if status is not None:
        wire.respond(status, _chat_payload(status=status))
    wire.failure = failure
    embedder = create_azure_openai_embedder(
        config=EmbeddingConfig(
            model="azure/embedding-deployment",
            api_key=SENSITIVE_VALUE,
            api_base="https://provider.invalid",
            timeout_seconds=_SDK_WIRE_TIMEOUT_SECONDS,
        )
    )
    with pytest.raises(error_type) as caught:
        sdk_runner.run(embedder.embed(texts=("text",)))
    assert SENSITIVE_VALUE not in "".join(traceback.format_exception(caught.value))
    [request] = wire.requests
    assert request.url.path == "/openai/v1/embeddings"
