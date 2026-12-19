import asyncio
from dataclasses import replace
import logging
import sys
import traceback
from types import ModuleType
from typing import Final

import pytest
from tests.integration.runtime.probes import run_isolated
from tests.unit.runtime.openai_fakes import (
    FakeAPIConnectionError,
    FakeAPIStatusError,
    FakeAPITimeoutError,
    FakeAuthenticationError,
    FakeBadRequestError,
    FakeInternalServerError,
    FakeNotFoundError,
    FakeOpenAI,
    FakePermissionDeniedError,
    FakeRateLimitError,
    FakeResponse,
    FakeUnprocessableEntityError,
)

from platform_kit_runtime.ai import (
    AIAuthenticationError,
    AIConfigurationError,
    AIDependencyError,
    AIFinishReason,
    AIMessage,
    AIProtocolError,
    AIRole,
    AIUnavailableError,
    TextGenerationConfig,
    TextRequest,
    create_text_generator,
)
from platform_kit_runtime.infrastructure.azure_openai import (
    AzureOpenAITextGenerator,
    OpenAITextGenerator,
    load_openai,
)

SENSITIVE_VALUE: Final[str] = "private-key-prompt-completion-endpoint"
ENDPOINT: Final[str] = "https://provider.invalid/openai/v1/"


def response_payload() -> dict[str, object]:
    return {
        "choices": [
            {
                "message": {"role": "assistant", "content": "answer"},
                "finish_reason": "stop",
            }
        ],
        "usage": {"prompt_tokens": 1, "completion_tokens": 2, "total_tokens": 3},
    }


@pytest.fixture
def sdk(monkeypatch: pytest.MonkeyPatch) -> FakeOpenAI:
    fake = FakeOpenAI()
    monkeypatch.setitem(sys.modules, "openai", fake.module)
    return fake


def config(*, model: str = "openai/test") -> TextGenerationConfig:
    return TextGenerationConfig(
        model=model,
        api_key=SENSITIVE_VALUE,
        api_base=(
            "https://gateway.invalid/team/v1/"
            if model.startswith("gateway/")
            else ENDPOINT
        ),
    )


def request() -> TextRequest:
    return TextRequest(messages=(AIMessage(role=AIRole.USER, content=SENSITIVE_VALUE),))


def entra_config(*, timeout_seconds: float = 30) -> TextGenerationConfig:
    return TextGenerationConfig(
        model="openai/deployment",
        api_base=ENDPOINT,
        entra_authentication=True,
        timeout_seconds=timeout_seconds,
    )


def test_missing_endpoint_fails_before_a_client_exists(sdk: FakeOpenAI) -> None:
    with pytest.raises(AIConfigurationError):
        replace(config(), api_base=None)
    assert sdk.clients == []


def test_caller_owned_token_provider_is_renewed_per_call(sdk: FakeOpenAI) -> None:
    calls: list[dict[str, object]] = []
    tokens = iter(("synthetic-first", "synthetic-renewed"))

    async def token_provider() -> str:
        return next(tokens)

    async def complete(**kwargs: object) -> FakeResponse:
        calls.append(kwargs)
        return FakeResponse(payload=response_payload())

    sdk.chat = complete
    generator = create_text_generator(
        config=entra_config(), token_provider=token_provider
    )

    async def scenario() -> None:
        for _ in range(2):
            assert (await generator.generate(request=request())).text == "answer"

    asyncio.run(scenario())
    assert sdk.bearers == ["synthetic-first", "synthetic-renewed"]
    assert all(call["model"] == "deployment" for call in calls)
    assert all(call["stream"] is False for call in calls)
    [client] = sdk.clients
    assert client["base_url"] == ENDPOINT
    assert client["default_query"] is None


@pytest.mark.parametrize("direct", [True, False])
@pytest.mark.parametrize("model", ["entra", "openai/test", "gateway/triage-job"])
def test_token_provider_and_auth_mode_must_match(
    sdk: FakeOpenAI, *, direct: bool, model: str
) -> None:
    async def token_provider() -> str:
        return SENSITIVE_VALUE

    configured = model == "entra"
    settings = entra_config() if configured else config(model=model)
    supplier = None if configured else token_provider
    if direct:
        module = load_openai()
        assert module is not None
        with pytest.raises(AIConfigurationError):
            OpenAITextGenerator(config=settings, sdk=module, token_provider=supplier)
    else:
        with pytest.raises(AIConfigurationError):
            create_text_generator(config=settings, token_provider=supplier)
    assert sdk.clients == []


def test_historical_azure_tracing_import_still_generates(sdk: FakeOpenAI) -> None:
    async def complete(**kwargs: object) -> FakeResponse:
        return FakeResponse(payload=response_payload())

    sdk.chat = complete
    module = load_openai()
    assert module is not None
    generator = AzureOpenAITextGenerator(config=config(), sdk=module)

    assert asyncio.run(generator.generate(request=request())).text == "answer"


@pytest.mark.parametrize("failure", ["exception", "empty", "newline", "timeout"])
def test_token_failures_are_safe_and_logged_once(
    sdk: FakeOpenAI, caplog: pytest.LogCaptureFixture, failure: str
) -> None:
    async def token_provider() -> str:
        if failure == "exception":
            raise RuntimeError(SENSITIVE_VALUE)
        if failure == "timeout":
            raise TimeoutError(SENSITIVE_VALUE)
        return "" if failure == "empty" else f"{SENSITIVE_VALUE}\n"

    async def complete(**kwargs: object) -> object:
        pytest.fail("Failed token acquisition must not call the SDK")

    sdk.chat = complete
    generator = create_text_generator(
        config=entra_config(), token_provider=token_provider
    )
    expected = AIUnavailableError if failure == "timeout" else AIAuthenticationError
    with pytest.raises(expected) as caught:
        asyncio.run(generator.generate(request=request()))
    assert SENSITIVE_VALUE not in "".join(traceback.format_exception(caught.value))
    assert SENSITIVE_VALUE not in caplog.text
    assert len(caplog.records) == 1
    assert vars(caplog.records[0])["ai_failure"] == caught.value.code


@pytest.mark.parametrize("cancel", [True, False])
def test_token_acquisition_shares_deadline_and_cancellation(
    sdk: FakeOpenAI, caplog: pytest.LogCaptureFixture, cancel: bool
) -> None:
    finished: list[bool] = []

    async def token_provider() -> str:
        try:
            await asyncio.Event().wait()
        finally:
            finished.append(True)
        return "unreachable"

    async def complete(**kwargs: object) -> object:
        pytest.fail("Unfinished token acquisition must not call the SDK")

    sdk.chat = complete
    generator = create_text_generator(
        config=entra_config(timeout_seconds=0.01), token_provider=token_provider
    )

    async def scenario() -> None:
        task = asyncio.create_task(generator.generate(request=request()))
        if cancel:
            await asyncio.sleep(0)
            task.cancel()
        expected = asyncio.CancelledError if cancel else AIUnavailableError
        with pytest.raises(expected):
            await task

    asyncio.run(scenario())
    assert finished == [True]
    assert len(caplog.records) == (0 if cancel else 1)


@pytest.mark.parametrize(
    "payload",
    [
        None,
        {},
        {"choices": []},
        {**response_payload(), "choices": [response_payload()["choices"]]},
        {
            **response_payload(),
            "choices": [
                {
                    "message": {"role": "assistant", "content": None},
                    "finish_reason": "stop",
                }
            ],
        },
        {
            **response_payload(),
            "choices": [
                {
                    "message": {"role": "assistant", "content": "answer"},
                    "finish_reason": None,
                }
            ],
        },
        {
            **response_payload(),
            "choices": [
                {
                    "message": {"role": "assistant", "content": "answer"},
                    "finish_reason": "tool_calls",
                }
            ],
        },
        {**response_payload(), "usage": None},
        {
            **response_payload(),
            "usage": {"prompt_tokens": True, "completion_tokens": 2, "total_tokens": 3},
        },
        {
            **response_payload(),
            "usage": {"prompt_tokens": -1, "completion_tokens": 2, "total_tokens": 1},
        },
        {
            **response_payload(),
            "usage": {"prompt_tokens": 1, "completion_tokens": 2, "total_tokens": 8},
        },
    ],
)
@pytest.mark.parametrize("model", ["openai/test", "gateway/review-job"])
def test_malformed_responses_never_fall_back(
    sdk: FakeOpenAI, payload: object, model: str
) -> None:
    async def complete(**kwargs: object) -> FakeResponse:
        return FakeResponse(payload=payload)

    sdk.chat = complete
    generator = create_text_generator(config=config(model=model))
    with pytest.raises(AIProtocolError):
        asyncio.run(generator.generate(request=request()))


@pytest.mark.parametrize(
    ("vendor_error", "safe_error"),
    [
        (FakeAuthenticationError(SENSITIVE_VALUE), AIAuthenticationError),
        (FakePermissionDeniedError(SENSITIVE_VALUE), AIAuthenticationError),
        (FakeBadRequestError(SENSITIVE_VALUE), AIConfigurationError),
        (FakeNotFoundError(SENSITIVE_VALUE), AIConfigurationError),
        (FakeUnprocessableEntityError(SENSITIVE_VALUE), AIConfigurationError),
        (FakeAPIConnectionError(SENSITIVE_VALUE), AIUnavailableError),
        (FakeAPITimeoutError(SENSITIVE_VALUE), AIUnavailableError),
        (FakeRateLimitError(SENSITIVE_VALUE), AIUnavailableError),
        (FakeInternalServerError(SENSITIVE_VALUE), AIUnavailableError),
        (FakeAPIStatusError(SENSITIVE_VALUE, status_code=409), AIUnavailableError),
        (FakeBadRequestError(SENSITIVE_VALUE, status_code=401), AIAuthenticationError),
        (FakeBadRequestError(SENSITIVE_VALUE, status_code=429), AIUnavailableError),
        (FakeAPIStatusError(SENSITIVE_VALUE, status_code=503), AIUnavailableError),
        (RuntimeError(SENSITIVE_VALUE), AIProtocolError),
    ],
)
@pytest.mark.parametrize("model", ["openai/test", "gateway/review-job"])
def test_sensitive_failures_have_no_vendor_exception_chain(
    sdk: FakeOpenAI,
    caplog: pytest.LogCaptureFixture,
    vendor_error: Exception,
    safe_error: type[Exception],
    model: str,
) -> None:
    async def complete(**kwargs: object) -> object:
        try:
            fail()
        except ValueError as error:
            raise vendor_error from error

    def fail() -> None:
        raise ValueError(SENSITIVE_VALUE)

    sdk.chat = complete
    generator = create_text_generator(config=config(model=model))
    with caplog.at_level(logging.WARNING), pytest.raises(safe_error) as caught:
        asyncio.run(generator.generate(request=request()))
    assert SENSITIVE_VALUE not in "".join(traceback.format_exception(caught.value))
    assert SENSITIVE_VALUE not in caplog.text
    assert len(caplog.records) == 1
    assert caught.value.__context__ is None
    assert caught.value.__cause__ is not None
    assert caught.value.__cause__.__context__ is None


def test_call_is_explicit_and_does_not_mutate_sdk_globals(sdk: FakeOpenAI) -> None:
    calls: list[dict[str, object]] = []

    async def complete(**kwargs: object) -> FakeResponse:
        calls.append(kwargs)
        return FakeResponse(payload=response_payload())

    sdk.chat = complete
    before = dict(vars(sdk.module))
    generator = create_text_generator(config=config())
    result = asyncio.run(generator.generate(request=request()))
    assert result.text == "answer"
    assert result.usage.total_tokens == 3
    assert vars(sdk.module) == before
    assert sdk.clients == [
        {
            "api_key": SENSITIVE_VALUE,
            "base_url": ENDPOINT,
            "timeout": 30,
            "max_retries": 0,
            "default_query": None,
        }
    ]
    assert calls == [
        {
            "model": "test",
            "messages": [{"role": "user", "content": SENSITIVE_VALUE}],
            "max_completion_tokens": 1024,
            "stream": False,
            "n": 1,
        }
    ]


@pytest.mark.parametrize("model", ["openai/test", "gateway/review-job"])
def test_cancellation_propagates_and_deadline_cancels_sdk(
    sdk: FakeOpenAI, caplog: pytest.LogCaptureFixture, model: str
) -> None:
    cancelled: list[bool] = []

    async def complete(**kwargs: object) -> object:
        try:
            await asyncio.Event().wait()
        finally:
            cancelled.append(True)

    sdk.chat = complete
    generator = create_text_generator(
        config=replace(config(model=model), timeout_seconds=0.01)
    )
    with pytest.raises(AIUnavailableError):
        asyncio.run(generator.generate(request=request()))
    assert cancelled == [True]
    assert len(caplog.records) == 1
    caplog.clear()

    async def cancel() -> None:
        task = asyncio.create_task(generator.generate(request=request()))
        await asyncio.sleep(0)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    asyncio.run(cancel())
    assert cancelled == [True, True]
    assert not caplog.records


@pytest.mark.parametrize("model", ["openai/test", "gateway/review-job"])
def test_missing_optional_dependency_is_safe(
    monkeypatch: pytest.MonkeyPatch, model: str
) -> None:
    def missing(name: str) -> ModuleType:
        raise ModuleNotFoundError(SENSITIVE_VALUE)

    monkeypatch.setattr(
        "platform_kit_runtime.infrastructure.azure_openai.import_module", missing
    )
    with pytest.raises(AIDependencyError) as caught:
        create_text_generator(config=config(model=model))
    assert SENSITIVE_VALUE not in "".join(traceback.format_exception(caught.value))


def test_health_and_ai_facade_import_without_optional_dependencies() -> None:
    script = """
import importlib.abc
import sys
class BlockSDK(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, path=None, target=None):
        if fullname.split('.')[0] in {
            'openai', 'httpx', 'aiohttp', 'azure', 'litellm', 'anthropic', 'mistralai'
        }:
            raise AssertionError('optional SDK imported')
sys.meta_path.insert(0, BlockSDK())
from platform_kit_runtime import RuntimeConfig, create_app
import platform_kit_runtime.ai
app = create_app(config=RuntimeConfig(), probes=())
assert app is not None
"""
    result = run_isolated(script)
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize(
    ("provider", "deployment", "api_base"),
    [
        ("azure/deployment", "deployment", "https://private.invalid"),
        ("azure_ai/test", "test", "https://private.invalid/"),
        ("openai/test", "test", "https://private.invalid/openai/v1/"),
    ],
)
def test_every_route_calls_the_v1_api(
    sdk: FakeOpenAI, provider: str, deployment: str, api_base: str
) -> None:
    calls: list[dict[str, object]] = []

    async def complete(**kwargs: object) -> FakeResponse:
        calls.append(kwargs)
        return FakeResponse(payload=response_payload())

    sdk.chat = complete
    generator = create_text_generator(
        config=TextGenerationConfig(
            model=provider,
            api_key=SENSITIVE_VALUE,
            api_base=api_base,
            api_version="preview",
            num_retries=2,
        )
    )
    asyncio.run(generator.generate(request=request()))
    assert calls[0]["model"] == deployment
    [client] = sdk.clients
    assert client["base_url"] == "https://private.invalid/openai/v1/"
    assert client["default_query"] == {"api-version": "preview"}
    assert client["max_retries"] == 2


@pytest.mark.parametrize("result", [None, {}, "answer", []])
def test_non_sdk_response_is_rejected(sdk: FakeOpenAI, result: object) -> None:
    async def complete(**kwargs: object) -> object:
        return result

    sdk.chat = complete
    with pytest.raises(AIProtocolError):
        asyncio.run(create_text_generator(config=config()).generate(request=request()))


def test_response_serialization_failure_is_sanitized(sdk: FakeOpenAI) -> None:
    class BrokenResponse(FakeResponse):
        def model_dump(self, *, warnings: bool = True) -> object:
            del warnings
            raise ValueError(SENSITIVE_VALUE)

    async def complete(**kwargs: object) -> BrokenResponse:
        return BrokenResponse(payload=None)

    sdk.chat = complete
    with pytest.raises(AIProtocolError) as caught:
        asyncio.run(create_text_generator(config=config()).generate(request=request()))
    assert SENSITIVE_VALUE not in "".join(traceback.format_exception(caught.value))


@pytest.mark.parametrize(
    "message",
    [
        {"role": "user", "content": "answer"},
        {"role": "assistant", "content": ["answer"]},
        {"role": "assistant", "content": "answer", "tool_calls": [{"id": "tool"}]},
        {"role": "assistant", "content": "answer", "function_call": {}},
        {"role": "assistant", "content": "answer", "refusal": ""},
    ],
)
def test_non_text_message_shapes_are_rejected(
    sdk: FakeOpenAI, message: dict[str, object]
) -> None:
    async def complete(**kwargs: object) -> FakeResponse:
        return FakeResponse(
            payload={
                **response_payload(),
                "choices": [{"message": message, "finish_reason": "stop"}],
            }
        )

    sdk.chat = complete
    with pytest.raises(AIProtocolError):
        asyncio.run(create_text_generator(config=config()).generate(request=request()))


@pytest.mark.parametrize(
    "fields",
    [
        {"tool_calls": []},
        {"tool_calls": None},
        {"function_call": None},
        {"refusal": None},
        {"tool_calls": [], "function_call": None, "refusal": None},
    ],
)
def test_empty_tool_and_refusal_fields_keep_text(
    sdk: FakeOpenAI, fields: dict[str, object]
) -> None:
    async def complete(**kwargs: object) -> FakeResponse:
        message = {"role": "assistant", "content": "answer", **fields}
        return FakeResponse(
            payload={
                **response_payload(),
                "choices": [{"message": message, "finish_reason": "stop"}],
            }
        )

    sdk.chat = complete
    result = asyncio.run(
        create_text_generator(config=config()).generate(request=request())
    )
    assert (result.text, result.finish_reason) == ("answer", AIFinishReason.STOP)


@pytest.mark.parametrize("content", ["", "truncated answer"])
def test_explicit_empty_text_and_truncation_are_not_fabricated(
    sdk: FakeOpenAI, content: str
) -> None:
    async def complete(**kwargs: object) -> FakeResponse:
        return FakeResponse(
            payload={
                **response_payload(),
                "choices": [
                    {
                        "message": {"role": "assistant", "content": content},
                        "finish_reason": "length",
                    }
                ],
            }
        )

    sdk.chat = complete
    result = asyncio.run(
        create_text_generator(config=config()).generate(request=request())
    )
    assert result.text == content
    assert result.finish_reason is AIFinishReason.LENGTH


def test_incompatible_optional_sdk_is_rejected(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setitem(sys.modules, "openai", ModuleType("openai"))
    with pytest.raises(AIDependencyError):
        create_text_generator(config=config())
