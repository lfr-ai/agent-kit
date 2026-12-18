"""Exercise the public agent runner with offline Decision and OpenAI transports."""

import asyncio
from collections.abc import AsyncGenerator, AsyncIterator, Iterator, Mapping
from contextlib import AsyncExitStack, asynccontextmanager
from http import HTTPStatus
from io import BytesIO
import json
from pathlib import Path
import traceback
from types import SimpleNamespace
import warnings

import aiohttp
import httpx
import pytest
from tests.integration.runtime import test_ai_sdk as sdk
from tests.integration.runtime.test_ai import ENDPOINT, entra_config

from platform_kit_runtime import agents
from platform_kit_runtime.ai import (
    AIError,
    AIProtocolError,
    AIUnavailableError,
    AIUsage,
    TextRequest,
    TextResult,
    create_text_generator,
)

sdk_runner = sdk.sdk_runner
wire = sdk.wire

_TEMPLATE = (
    Path(__file__).resolve().parents[3]
    / "packages/ai/.apm/skills/kit-agent-systems/assets/decision_request.json.template"
)
_FOUNDRY = "https://example.services.ai.azure.com"
_THRESHOLD = 0.8
_DECISION_BEARER = "synthetic-decision-only"
_CHAT_BEARER = "synthetic-chat-only"
_PROMPT = "Count  these private words."
_CALL_ID = "call-local-17"
_COUNT = "word_count"


class _Content:
    def __init__(self, payload: Mapping[str, object]) -> None:
        self.buffer = BytesIO(json.dumps(payload).encode())

    async def read(self, n: int = -1) -> bytes:
        return self.buffer.read(n)

    async def iter_chunked(self, n: int) -> AsyncIterator[bytes]:
        while chunk := await self.read(n):
            yield chunk


@pytest.fixture
def decision(
    monkeypatch: pytest.MonkeyPatch, wire: sdk.MockWire
) -> Iterator[dict[str, object]]:
    monkeypatch.delenv("OPENAI_CUSTOM_HEADERS", raising=False)
    expected = json.loads(_TEMPLATE.read_text(encoding="utf-8"))
    expected.update(model="router", state=_PROMPT)
    route: dict[str, object] = {
        "type": "choice",
        "choice": "agent",
        "probabilities": {"agent": 1.0, "direct": 0.0, "review": 0.0, "fleet": 0.0},
    }
    sessions: list[aiohttp.ClientSession] = []

    @asynccontextmanager
    async def post(
        session: aiohttp.ClientSession,
        url: str,
        *,
        headers: Mapping[str, str],
        **options: object,
    ) -> AsyncGenerator[SimpleNamespace]:
        sessions.append(session)
        assert not wire.requests, "Chat must wait for the Decision response"
        assert str(url) == f"{_FOUNDRY}/providers/microsoft/v1/systemone"
        assert options["allow_redirects"] is False
        assert not options.get("params")
        sent = httpx.Headers(headers)
        assert sent["authorization"] == f"Bearer {_DECISION_BEARER}"
        assert "api-key" not in sent
        data = options.get("data")
        body = json.loads(data) if isinstance(data, bytes | str) else options["json"]
        assert body == expected
        payload = {
            "model": "microsoft-decision-1.1",
            "answers": {"route": route},
            "usage": {"input_tokens": 3, "output_tokens": 1},
        }
        yield SimpleNamespace(status=HTTPStatus.OK, content=_Content(payload))

    monkeypatch.setattr(aiohttp.ClientSession, "post", post)
    yield route
    [session] = sessions
    assert session.closed, "Runner did not close its Decision session"
    # Check before the shared wire fixture closes any remaining pools.
    assert all(client.is_closed for client in wire._clients), "OpenAI pool leaked"


class _NoGeneration:
    async def generate(self, *, request: TextRequest) -> TextResult:
        pytest.fail(f"Unexpected generation for {len(request.messages)} messages")


async def _chat_token() -> str:
    return _CHAT_BEARER


async def _decision_token() -> str:
    return _DECISION_BEARER


def test_lifespan_releases_the_generator_if_agent_startup_fails(
    sdk_runner: asyncio.Runner, wire: sdk.MockWire
) -> None:
    async def start() -> None:
        async with AsyncExitStack() as stack:
            create_text_generator(
                config=entra_config(), token_provider=_chat_token, stack=stack
            )
            raise RuntimeError

    with pytest.raises(RuntimeError):
        sdk_runner.run(start())
    [client] = wire._clients
    assert client.is_closed
    assert not wire.requests


async def _run() -> agents.AgentResult:
    async with agents.open_agent_runner(
        decision=agents.DecisionConfig(
            endpoint=_FOUNDRY, deployment="router", threshold=_THRESHOLD
        ),
        config=entra_config(timeout_seconds=sdk._SDK_WIRE_TIMEOUT_SECONDS),
        token_provider=_chat_token,
        decision_token_provider=_decision_token,
        generator=_NoGeneration(),
    ) as runner:
        return await runner.run(prompt=_PROMPT)


def _call(
    *, name: str = _COUNT, arguments: str = "{}", call_id: str = _CALL_ID
) -> dict[str, object]:
    return {
        "id": call_id,
        "type": "function",
        "function": {"name": name, "arguments": arguments},
    }


def _tool_turn(*calls: dict[str, object]) -> dict[str, object]:
    return {
        **sdk._chat_payload(status=HTTPStatus.OK),
        "choices": [
            {
                "index": 0,
                "finish_reason": "tool_calls",
                "message": {
                    "role": "assistant",
                    "content": None,
                    "tool_calls": list(calls),
                },
            }
        ],
        "usage": {"prompt_tokens": 4, "completion_tokens": 2, "total_tokens": 6},
    }


@pytest.mark.usefixtures("decision")
def test_agent_replays_one_local_count_by_id_then_returns_the_final_answer(
    sdk_runner: asyncio.Runner, wire: sdk.MockWire
) -> None:
    wire.respond(HTTPStatus.OK, _tool_turn(_call()))
    wire.respond(HTTPStatus.OK, sdk._chat_payload(status=HTTPStatus.OK))

    result = sdk_runner.run(_run())

    assert result.route is agents.AgentRoute.AGENT
    assert result.text == "synthetic answer"
    assert result.tools == (_COUNT,)
    assert result.usage == AIUsage(input_tokens=8, output_tokens=5, total_tokens=13)
    for request in wire.requests:
        assert request.method == "POST"
        assert str(request.url) == f"{ENDPOINT}chat/completions"
        assert request.headers["authorization"] == f"Bearer {_CHAT_BEARER}"
        assert "api-key" not in request.headers
    [(_, first), (_, followup)] = wire.sent()
    assert isinstance(first, dict)
    assert isinstance(followup, dict)
    assert first["model"] == followup["model"] == "deployment"
    assert {"role": "user", "content": _PROMPT} in first["messages"]
    assert first["parallel_tool_calls"] is False
    assert {tool["function"]["name"] for tool in first["tools"]} == {
        _COUNT,
        "review",
        "summarize",
    }
    *history, assistant, output = followup["messages"]
    assert history == first["messages"]
    assert assistant["role"] == "assistant"
    assert assistant["tool_calls"] == [_call()]
    assert output == {"role": "tool", "tool_call_id": _CALL_ID, "content": "4"}


def test_below_threshold_stops_before_chat_and_retains_only_decision_usage(
    decision: dict[str, object], sdk_runner: asyncio.Runner, wire: sdk.MockWire
) -> None:
    decision["probabilities"] = {
        "agent": 0.79,
        "direct": 0.21,
        "review": 0.0,
        "fleet": 0.0,
    }

    result = sdk_runner.run(_run())

    assert result.route is agents.AgentRoute.REVIEW
    assert result.text is None
    assert result.tools == ()
    assert result.usage == AIUsage(input_tokens=3, output_tokens=1, total_tokens=4)
    assert not wire.requests


def _assert_rejected(
    loop: asyncio.Runner,
    caplog: pytest.LogCaptureFixture,
    expected: type[AIError] = AIProtocolError,
) -> None:
    with pytest.raises(expected) as caught:
        loop.run(_run())
    assert str(caught.value) == expected.message
    diagnostics = "".join(traceback.format_exception(caught.value)) + caplog.text
    for private in (_PROMPT, sdk.SENSITIVE_VALUE, _DECISION_BEARER, _CHAT_BEARER):
        assert private not in diagnostics


@pytest.mark.parametrize(
    "invalid",
    [
        pytest.param({"choice": sdk.SENSITIVE_VALUE}, id="unknown-route"),
        pytest.param({"type": "score"}, id="not-a-choice"),
        pytest.param({"choice": "direct"}, id="choice-contradicts-probabilities"),
        pytest.param(
            {"probabilities": {"agent": 1, "direct": 1, "review": 0, "fleet": 0}},
            id="invalid-mass",
        ),
        pytest.param({"probabilities": {"agent": 1.0}}, id="missing-alternatives"),
        pytest.param(
            {"probabilities": {"agent": True, "direct": 0, "review": 0, "fleet": 0}},
            id="boolean-probability",
        ),
    ],
)
def test_malformed_decision_never_dispatches_to_chat(
    decision: dict[str, object],
    sdk_runner: asyncio.Runner,
    wire: sdk.MockWire,
    caplog: pytest.LogCaptureFixture,
    invalid: dict[str, object],
) -> None:
    decision.update(invalid)
    _assert_rejected(sdk_runner, caplog)
    assert not wire.requests


@pytest.mark.usefixtures("decision")
@pytest.mark.parametrize(
    "calls",
    [
        pytest.param(
            (_call(arguments=json.dumps({"prompt": sdk.SENSITIVE_VALUE})),),
            id="substituted-prompt",
        ),
        pytest.param((_call(arguments=sdk.SENSITIVE_VALUE),), id="invalid-json"),
        pytest.param((_call(name=sdk.SENSITIVE_VALUE),), id="unknown-tool"),
        pytest.param((_call(), _call(name="review", call_id="second")), id="batch"),
    ],
)
def test_invalid_tool_turn_never_sends_an_observation_or_retries(
    sdk_runner: asyncio.Runner,
    wire: sdk.MockWire,
    caplog: pytest.LogCaptureFixture,
    calls: tuple[dict[str, object], ...],
) -> None:
    wire.respond(HTTPStatus.OK, _tool_turn(*calls))
    _assert_rejected(sdk_runner, caplog)
    assert len(wire.requests) == 1


@pytest.mark.usefixtures("decision")
def test_over_budget_answer_never_reaches_the_caller(
    sdk_runner: asyncio.Runner, wire: sdk.MockWire, caplog: pytest.LogCaptureFixture
) -> None:
    payload = sdk._chat_payload(status=HTTPStatus.OK)
    payload["usage"] = {
        "prompt_tokens": 1,
        "completion_tokens": 1025,
        "total_tokens": 1026,
    }
    wire.respond(HTTPStatus.OK, payload)
    _assert_rejected(sdk_runner, caplog)
    assert len(wire.requests) == 1


@pytest.mark.usefixtures("decision")
def test_malformed_chat_body_is_a_content_free_protocol_failure(
    sdk_runner: asyncio.Runner, wire: sdk.MockWire, caplog: pytest.LogCaptureFixture
) -> None:
    wire.responses.append(
        httpx.Response(
            HTTPStatus.OK,
            headers={"content-type": "application/json"},
            content=sdk.SENSITIVE_VALUE,
        )
    )
    _assert_rejected(sdk_runner, caplog)
    assert len(wire.requests) == 1


@pytest.mark.usefixtures("decision")
@pytest.mark.parametrize("strict", [False, True])
def test_malformed_provider_content_is_private_even_in_sdk_warnings(
    sdk_runner: asyncio.Runner,
    wire: sdk.MockWire,
    caplog: pytest.LogCaptureFixture,
    monkeypatch: pytest.MonkeyPatch,
    *,
    strict: bool,
) -> None:
    create = wire._create

    def client(**options: object) -> object:
        return create(**options, _strict_response_validation=strict)

    monkeypatch.setattr(wire, "_create", client)
    payload = sdk._chat_payload(status=HTTPStatus.OK)
    payload["choices"] = [
        {
            "index": 0,
            "finish_reason": "stop",
            "message": {
                "role": "assistant",
                "content": {"text": sdk.SENSITIVE_VALUE},
            },
        }
    ]
    wire.respond(HTTPStatus.OK, payload)
    with warnings.catch_warnings(record=True) as emitted:
        warnings.simplefilter("always")
        _assert_rejected(sdk_runner, caplog)
    assert all(sdk.SENSITIVE_VALUE not in str(item.message) for item in emitted)


@pytest.mark.usefixtures("decision")
def test_chat_timeout_is_sanitized_and_does_not_fall_back(
    sdk_runner: asyncio.Runner, wire: sdk.MockWire, caplog: pytest.LogCaptureFixture
) -> None:
    wire.failure = httpx.ReadTimeout(sdk.SENSITIVE_VALUE)
    _assert_rejected(sdk_runner, caplog, AIUnavailableError)
    assert len(wire.requests) == 1
