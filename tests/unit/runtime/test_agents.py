import asyncio
from dataclasses import FrozenInstanceError, replace
from enum import StrEnum
import inspect

import pytest

from platform_kit_runtime import agents
from platform_kit_runtime.ai import (
    AIFinishReason,
    AIProtocolError,
    AIUnavailableError,
    AIUsage,
    TextRequest,
    TextResult,
)
from platform_kit_runtime.application.ai import TextGenerationService

_PROMPT = "Count  these\twords\nplease."
_CERTAIN = 1.0
_THRESHOLD = 0.8
_BELOW_THRESHOLD = 0.799
_DEADLINE_SECONDS = 0.01
_GUARD_SECONDS = 2.0
_COUNT = agents.ToolCall(call_id="one", name="word_count")
_SUMMARY = agents.ToolCall(call_id="two", name="summarize")
_REVIEW = agents.ToolCall(call_id="three", name="review")
_COUNTED = agents.ToolResult(call=_COUNT, content="4")
_ROUTING_USAGE = AIUsage(input_tokens=1, output_tokens=2, total_tokens=3)
_CALL_USAGE = AIUsage(input_tokens=3, output_tokens=1, total_tokens=4)
_FINAL = agents.AgentTurn(
    text="Chat answer", usage=AIUsage(input_tokens=4, output_tokens=2, total_tokens=6)
)
_GENERATED = TextResult(
    text="Generated answer",
    finish_reason=AIFinishReason.STOP,
    usage=AIUsage(input_tokens=5, output_tokens=3, total_tokens=8),
)
_DRAFTS = (
    replace(_GENERATED, text="North finding", usage=_CALL_USAGE),
    replace(_GENERATED, text="South finding", usage=_FINAL.usage),
)
_TRUNCATED = replace(_GENERATED, finish_reason=AIFinishReason.LENGTH)


class _Router:
    def __init__(self, route: agents.AgentRoute, probability: float = _CERTAIN) -> None:
        self.decision = agents.RoutingDecision(
            route=route, probability=probability, usage=_ROUTING_USAGE
        )
        self.prompts: list[str] = []

    async def decide(self, *, prompt: str) -> agents.RoutingDecision:
        self.prompts.append(prompt)
        return self.decision


class _Chat:
    def __init__(self, *calls: agents.ToolCall) -> None:
        self.calls = iter(calls)
        self.histories: list[tuple[agents.ToolResult, ...]] = []

    async def turn(
        self, *, prompt: str, results: tuple[agents.ToolResult, ...]
    ) -> agents.AgentTurn:
        assert prompt == _PROMPT
        self.histories.append(results)
        call = next(self.calls, None)
        if call is None:
            return _FINAL
        return agents.AgentTurn(call=call, usage=_CALL_USAGE)


class _Generator:
    def __init__(
        self, *replies: TextResult, barrier: asyncio.Barrier | None = None
    ) -> None:
        self.replies = iter(replies)
        self.barrier = barrier
        self.prompts: list[str] = []

    async def generate(self, *, request: TextRequest) -> TextResult:
        assert isinstance(request, TextRequest)
        self.prompts.append("\n".join(message.content for message in request.messages))
        reply = next(self.replies)
        if self.barrier is not None and len(self.prompts) <= self.barrier.parties:
            await self.barrier.wait()
        return reply


def test_route_wire_values() -> None:
    assert issubclass(agents.AgentRoute, StrEnum)
    assert {route.name: route.value for route in agents.AgentRoute} == {
        "DIRECT": "direct",
        "AGENT": "agent",
        "FLEET": "fleet",
        "REVIEW": "review",
    }


def test_agent_records_are_frozen_and_keyword_only() -> None:
    decision = _Router(agents.AgentRoute.AGENT).decision
    for record in (decision, _FINAL, _COUNT, _COUNTED):
        for name, parameter in inspect.signature(type(record)).parameters.items():
            assert parameter.kind is inspect.Parameter.KEYWORD_ONLY
            with pytest.raises(FrozenInstanceError):
                setattr(record, name, getattr(record, name))


@pytest.mark.parametrize(
    ("route", "probability"),
    [(agents.AgentRoute.FLEET, _BELOW_THRESHOLD), (agents.AgentRoute.REVIEW, _CERTAIN)],
)
def test_review_stops_after_routing(
    route: agents.AgentRoute, probability: float
) -> None:
    router = _Router(route, probability)
    chat, generator = _Chat(), _Generator()
    service = agents.AgentService(router=router, chat=chat, generator=generator)

    result = asyncio.run(service.run(prompt=_PROMPT))

    assert router.prompts == [_PROMPT]
    assert result.route is agents.AgentRoute.REVIEW
    assert result.text is None
    assert result.tools == ()
    assert result.usage == _ROUTING_USAGE
    assert chat.histories == []
    assert generator.prompts == []


def test_direct_at_threshold_generates_once_and_includes_routing_usage() -> None:
    router = _Router(agents.AgentRoute.DIRECT, _THRESHOLD)
    chat, generator = _Chat(), _Generator(_GENERATED)
    service = agents.AgentService(router=router, chat=chat, generator=generator)

    result = asyncio.run(service.run(prompt=_PROMPT))

    assert router.prompts == [_PROMPT]
    assert chat.histories == []
    assert len(generator.prompts) == 1
    assert _PROMPT in generator.prompts[0]
    assert result.route is agents.AgentRoute.DIRECT
    assert result.text == _GENERATED.text
    assert result.tools == ()
    assert result.usage == AIUsage(input_tokens=6, output_tokens=5, total_tokens=11)


def test_nested_inference_failure_logs_once_per_run(
    caplog: pytest.LogCaptureFixture,
) -> None:
    class Unavailable:
        async def generate(self, *, request: TextRequest) -> TextResult:
            assert request.messages
            raise AIUnavailableError

    generator = TextGenerationService(generator=Unavailable())
    service = agents.AgentService(
        router=_Router(agents.AgentRoute.DIRECT), chat=_Chat(), generator=generator
    )
    with pytest.raises(AIUnavailableError):
        asyncio.run(service.run(prompt=_PROMPT))
    assert [vars(record)["ai_failure"] for record in caplog.records] == [
        AIUnavailableError.code
    ]
    assert _PROMPT not in caplog.text


@pytest.mark.parametrize("specialist", [_SUMMARY, _REVIEW], ids=["summary", "review"])
def test_agent_returns_ordered_tool_results_then_accepts_only_a_final_answer(
    specialist: agents.ToolCall,
) -> None:
    chat, generator = _Chat(_COUNT, specialist), _Generator(_GENERATED)
    service = agents.AgentService(
        router=_Router(agents.AgentRoute.AGENT, _BELOW_THRESHOLD),
        chat=chat,
        generator=generator,
        threshold=_BELOW_THRESHOLD,
    )

    result = asyncio.run(service.run(prompt=_PROMPT))

    report = agents.ToolResult(call=specialist, content=_GENERATED.text)
    assert chat.histories == [(), (_COUNTED,), (_COUNTED, report)]
    assert len(generator.prompts) == 1
    assert _PROMPT in generator.prompts[0]
    assert result.route is agents.AgentRoute.AGENT
    assert result.text == _FINAL.text
    assert result.tools == (_COUNT.name, specialist.name)
    assert result.usage == AIUsage(input_tokens=16, output_tokens=9, total_tokens=25)


@pytest.mark.parametrize(
    ("calls", "generations"),
    [
        pytest.param((replace(_COUNT, name="write"),), 0, id="unknown-tool"),
        pytest.param((_COUNT, replace(_COUNT, call_id="new")), 0, id="repeated-tool"),
        pytest.param(
            (_COUNT, replace(_SUMMARY, call_id=_COUNT.call_id)), 0, id="repeated-id"
        ),
        pytest.param((_COUNT, _SUMMARY, _REVIEW), 1, id="third-distinct-tool"),
    ],
)
def test_agent_rejects_invalid_calls_before_execution(
    calls: tuple[agents.ToolCall, ...], generations: int
) -> None:
    chat, generator = _Chat(*calls), _Generator(_GENERATED)
    service = agents.AgentService(
        router=_Router(agents.AgentRoute.AGENT), chat=chat, generator=generator
    )

    with pytest.raises(AIProtocolError):
        asyncio.run(service.run(prompt=_PROMPT))

    assert len(chat.histories) == len(calls)
    assert len(generator.prompts) == generations


def test_fleet_runs_two_workers_concurrently_then_synthesizes_both_answers() -> None:
    barrier = asyncio.Barrier(len(_DRAFTS))
    generator = _Generator(*_DRAFTS, _GENERATED, barrier=barrier)
    chat = _Chat()
    service = agents.AgentService(
        router=_Router(agents.AgentRoute.FLEET), chat=chat, generator=generator
    )

    result = asyncio.run(asyncio.wait_for(service.run(prompt=_PROMPT), _GUARD_SECONDS))

    first, second, synthesis = generator.prompts
    assert _PROMPT in first
    assert _PROMPT in second
    for draft in _DRAFTS:
        assert draft.text in synthesis
    assert chat.histories == []
    assert result.route is agents.AgentRoute.FLEET
    assert result.text == _GENERATED.text
    assert result.tools == ()
    assert result.usage == AIUsage(input_tokens=13, output_tokens=8, total_tokens=21)


def test_fleet_cancellation_takes_precedence_over_a_ready_specialist_failure(
    caplog: pytest.LogCaptureFixture,
) -> None:
    async def run() -> None:
        class Interrupted:
            async def generate(self, *, request: TextRequest) -> TextResult:
                assert request.messages
                task.cancel()
                raise AIProtocolError

        service = agents.AgentService(
            router=_Router(agents.AgentRoute.FLEET),
            chat=_Chat(),
            generator=Interrupted(),
        )
        task = asyncio.create_task(service.run(prompt=_PROMPT))
        with pytest.raises(asyncio.CancelledError):
            await task

    asyncio.run(run())
    assert not caplog.records


@pytest.mark.parametrize(
    ("route", "replies"),
    [
        pytest.param(agents.AgentRoute.DIRECT, (_TRUNCATED,), id="direct"),
        pytest.param(agents.AgentRoute.AGENT, (_TRUNCATED,), id="specialist"),
        pytest.param(agents.AgentRoute.FLEET, (_DRAFTS[0], _TRUNCATED), id="worker"),
        pytest.param(agents.AgentRoute.FLEET, (*_DRAFTS, _TRUNCATED), id="synthesis"),
    ],
)
def test_truncated_text_is_never_used(
    route: agents.AgentRoute, replies: tuple[TextResult, ...]
) -> None:
    chat, generator = _Chat(_SUMMARY), _Generator(*replies)
    service = agents.AgentService(router=_Router(route), chat=chat, generator=generator)

    with pytest.raises(AIProtocolError):
        asyncio.run(service.run(prompt=_PROMPT))

    assert len(generator.prompts) == len(replies)
    assert chat.histories == ([()] if route is agents.AgentRoute.AGENT else [])


@pytest.mark.parametrize("cancel", [False, True], ids=["deadline", "caller-cancel"])
def test_only_deadline_expiry_becomes_unavailable(*, cancel: bool) -> None:
    started = asyncio.Event()

    class BlockedGenerator:
        async def generate(self, *, request: TextRequest) -> TextResult:
            assert request.messages
            started.set()
            return await asyncio.Future[TextResult]()

    service = agents.AgentService(
        router=_Router(agents.AgentRoute.DIRECT),
        chat=_Chat(),
        generator=BlockedGenerator(),
        timeout_seconds=_GUARD_SECONDS if cancel else _DEADLINE_SECONDS,
    )

    async def run() -> None:
        task = asyncio.create_task(service.run(prompt=_PROMPT))
        if cancel:
            await started.wait()
            task.cancel()
        await task

    expected = asyncio.CancelledError if cancel else AIUnavailableError
    with pytest.raises(expected):
        asyncio.run(asyncio.wait_for(run(), timeout=_GUARD_SECONDS))
    assert started.is_set()
