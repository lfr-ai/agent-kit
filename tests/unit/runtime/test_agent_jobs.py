import asyncio
from dataclasses import FrozenInstanceError, replace
from enum import StrEnum
import inspect
from typing import TypedDict
from uuid import UUID

import pytest

from platform_kit_runtime.agents import (
    AgentJob,
    AgentJobError,
    AgentJobs,
    AgentResult,
    AgentRoute,
    JobState,
)
from platform_kit_runtime.ai import AIError, AIUnavailableError, AIUsage

_JOB_ID = UUID("11111111-1111-4111-8111-111111111111")
_PROMPTS = ("Private north forecast", "Private south forecast")
_DEFAULT_TIMEOUT_SECONDS = 3600
_MAX_ATTEMPTS = 3
_NORTH = AgentResult(
    route=AgentRoute.DIRECT,
    text="North answer",
    tools=(),
    usage=AIUsage(input_tokens=3, output_tokens=2, total_tokens=5),
)
_SOUTH = replace(_NORTH, text="South answer")
_REVIEW = replace(_NORTH, route=AgentRoute.REVIEW, text=None)


class _JobKey(TypedDict):
    job_id: UUID
    tenant_id: str
    subject_id: str


def _key(*, tenant_id: str = "tenant-a", subject_id: str = "subject-a") -> _JobKey:
    return _JobKey(job_id=_JOB_ID, tenant_id=tenant_id, subject_id=subject_id)


class _Clock:
    def __init__(self) -> None:
        self.now = 1_800_000_000

    def __call__(self) -> int:
        return self.now


class _Store:
    def __init__(self) -> None:
        self.jobs: dict[UUID, AgentJob] = {}

    async def insert(self, job: AgentJob) -> bool:
        if job.job_id in self.jobs:
            return False
        self.jobs[job.job_id] = job
        return True

    async def get(self, job_id: UUID) -> AgentJob | None:
        return self.jobs.get(job_id)

    async def ready(self, *, now: int) -> AgentJob | None:
        for job in self.jobs.values():
            if job.state is JobState.QUEUED:
                return job
            if job.state is JobState.RUNNING and job.lease_until <= now:
                return job
        return None

    async def replace(self, job: AgentJob, *, expected_version: int) -> bool:
        current = self.jobs.get(job.job_id)
        if current is None or current.version != expected_version:
            return False
        self.jobs[job.job_id] = job
        return True


class _Runner:
    def __init__(
        self, *outcomes: AgentResult | AIError | asyncio.CancelledError
    ) -> None:
        self.outcomes = iter(outcomes)
        self.prompts: list[str] = []

    async def run(self, *, prompt: str) -> AgentResult:
        self.prompts.append(prompt)
        outcome = next(self.outcomes)
        if isinstance(outcome, AgentResult):
            return outcome
        raise outcome


def test_submission_returns_a_frozen_keyword_only_job_without_prompts_in_repr() -> None:
    clock = _Clock()
    jobs = AgentJobs(store=_Store(), runner=_Runner(), clock=clock)

    job = asyncio.run(jobs.submit(**_key(), prompts=_PROMPTS))

    assert isinstance(job, AgentJob)
    assert isinstance(job.state, StrEnum)
    assert job.state is JobState.QUEUED
    assert job.job_id == _JOB_ID
    assert job.expires_at == clock.now + _DEFAULT_TIMEOUT_SECONDS
    assert job.prompts == _PROMPTS
    assert job.results == ()
    for prompt in _PROMPTS:
        assert prompt not in repr(job)
    for name, parameter in inspect.signature(AgentJob).parameters.items():
        assert parameter.kind is inspect.Parameter.KEYWORD_ONLY
        with pytest.raises(FrozenInstanceError):
            setattr(job, name, getattr(job, name))


def test_only_the_owner_can_replay_an_unchanged_submission() -> None:
    async def verify() -> None:
        clock = _Clock()
        jobs = AgentJobs(store=_Store(), runner=_Runner(), clock=clock)
        with pytest.raises(AgentJobError) as missing:
            await jobs.status(**_key())
        message = str(missing.value)
        assert message.strip()

        original = await jobs.submit(**_key(), prompts=_PROMPTS)
        clock.now += 1
        assert await jobs.submit(**_key(), prompts=_PROMPTS) == original
        with pytest.raises(AgentJobError) as changed:
            await jobs.submit(**_key(), prompts=_PROMPTS[::-1])
        assert str(changed.value) == message

        for other in (_key(tenant_id="tenant-b"), _key(subject_id="subject-b")):
            with pytest.raises(AgentJobError) as duplicate:
                await jobs.submit(**other, prompts=_PROMPTS)
            assert str(duplicate.value) == message
            for operation in (jobs.status, jobs.cancel):
                with pytest.raises(AgentJobError) as denied:
                    await operation(**other)
                assert str(denied.value) == message
        assert await jobs.status(**_key()) == original

    asyncio.run(verify())


@pytest.mark.parametrize(
    ("prompts", "timeout_seconds"),
    [
        pytest.param((), _DEFAULT_TIMEOUT_SECONDS, id="no-steps"),
        pytest.param((_PROMPTS[0], " \t"), _DEFAULT_TIMEOUT_SECONDS, id="blank-step"),
        pytest.param(_PROMPTS, 0, id="zero-timeout"),
    ],
)
def test_invalid_submission_writes_nothing(
    prompts: tuple[str, ...], timeout_seconds: int
) -> None:
    async def verify() -> None:
        store = _Store()
        jobs = AgentJobs(store=store, runner=_Runner(), clock=_Clock())
        with pytest.raises(AgentJobError):
            await jobs.submit(
                **_key(), prompts=prompts, timeout_seconds=timeout_seconds
            )
        assert not store.jobs

    asyncio.run(verify())


def test_restart_continues_after_the_completed_step_without_replaying_it() -> None:
    async def verify() -> None:
        store, clock = _Store(), _Clock()
        first, second = _Runner(_NORTH), _Runner(_SOUTH)
        jobs = AgentJobs(store=store, runner=first, clock=clock)
        submitted = await jobs.submit(**_key(), prompts=_PROMPTS)

        assert await jobs.work_once() is JobState.QUEUED
        checkpoint = await jobs.status(**_key())
        assert checkpoint.results == (_NORTH,)
        assert checkpoint.version > submitted.version
        assert first.prompts == [_PROMPTS[0]]

        restarted = AgentJobs(store=store, runner=second, clock=clock)
        assert await restarted.submit(**_key(), prompts=_PROMPTS) == checkpoint
        assert await restarted.work_once() is JobState.SUCCEEDED
        finished = await restarted.status(**_key())
        assert finished.state is JobState.SUCCEEDED
        assert finished.results == (_NORTH, _SOUTH)
        assert await restarted.work_once() is None
        assert second.prompts == [_PROMPTS[1]]

    asyncio.run(verify())


@pytest.mark.parametrize(
    ("outcome", "expected"),
    [
        pytest.param(_REVIEW, JobState.REVIEW, id="review"),
        pytest.param(AIUnavailableError(), JobState.FAILED, id="ai-error"),
    ],
)
def test_review_or_inference_failure_stops_remaining_steps(
    outcome: AgentResult | AIError, expected: JobState
) -> None:
    async def verify() -> None:
        runner = _Runner(outcome)
        jobs = AgentJobs(store=_Store(), runner=runner, clock=_Clock())
        await jobs.submit(**_key(), prompts=_PROMPTS)

        assert await jobs.work_once() is expected
        assert (await jobs.status(**_key())).state is expected
        assert await jobs.work_once() is None
        assert runner.prompts == [_PROMPTS[0]]

    asyncio.run(verify())


def test_owner_cancellation_fences_a_late_worker_result() -> None:
    store, clock = _Store(), _Clock()
    owner = AgentJobs(store=store, runner=_Runner(), clock=clock)

    class LateRunner:
        async def run(self, *, prompt: str) -> AgentResult:
            assert prompt == _PROMPTS[0]
            assert (await owner.status(**_key())).state is JobState.RUNNING
            assert (await owner.cancel(**_key())).state is JobState.CANCELLED
            return _NORTH

    async def verify() -> None:
        await owner.submit(**_key(), prompts=_PROMPTS)
        worker = AgentJobs(store=store, runner=LateRunner(), clock=clock)
        await worker.work_once()

        cancelled = await owner.status(**_key())
        assert cancelled.state is JobState.CANCELLED
        assert cancelled.results == ()
        assert await worker.work_once() is None

    asyncio.run(verify())


def test_invalid_answer_fails_without_retrying_a_paid_call() -> None:
    class InvalidRunner:
        async def run(self, *, prompt: str) -> AgentResult:
            assert prompt == _PROMPTS[0]
            return replace(_NORTH, text="not storable\0")

    async def verify() -> None:
        clock = _Clock()
        jobs = AgentJobs(store=_Store(), runner=InvalidRunner(), clock=clock)
        await jobs.submit(**_key(), prompts=_PROMPTS)
        assert await jobs.work_once() is JobState.FAILED
        assert not (await jobs.status(**_key())).results
        clock.now += _DEFAULT_TIMEOUT_SECONDS
        assert await jobs.work_once() is None

    asyncio.run(verify())


def test_expiry_at_the_deadline_fails_without_calling_the_runner() -> None:
    async def verify() -> None:
        clock, runner = _Clock(), _Runner()
        jobs = AgentJobs(store=_Store(), runner=runner, clock=clock)
        await jobs.submit(**_key(), prompts=_PROMPTS, timeout_seconds=1)
        clock.now += 1

        assert await jobs.work_once() is JobState.FAILED
        assert (await jobs.status(**_key())).state is JobState.FAILED
        assert await jobs.work_once() is None
        assert runner.prompts == []

    asyncio.run(verify())


def test_expiry_during_inference_discards_the_answer_and_reports_failure() -> None:
    clock = _Clock()

    class LateRunner:
        async def run(self, *, prompt: str) -> AgentResult:
            assert prompt == _PROMPTS[0]
            clock.now += 1
            return _NORTH

    async def verify() -> None:
        jobs = AgentJobs(store=_Store(), runner=LateRunner(), clock=clock)
        await jobs.submit(**_key(), prompts=_PROMPTS, timeout_seconds=1)
        assert await jobs.work_once() is JobState.FAILED
        snapshot = await jobs.status(**_key())
        assert snapshot.state is JobState.FAILED
        assert not snapshot.results

    asyncio.run(verify())


def test_worker_cancellation_propagates_and_restart_waits_for_lease_expiry() -> None:
    async def verify() -> None:
        store, clock = _Store(), _Clock()
        interrupted = _Runner(asyncio.CancelledError())
        jobs = AgentJobs(store=store, runner=interrupted, clock=clock)
        await jobs.submit(**_key(), prompts=(_PROMPTS[0],))
        with pytest.raises(asyncio.CancelledError):
            await jobs.work_once()
        leased = await jobs.status(**_key())
        assert leased.state is JobState.RUNNING
        assert leased.results == ()
        assert leased.lease_until > clock.now

        runner = _Runner(_NORTH)
        restarted = AgentJobs(store=store, runner=runner, clock=clock)
        clock.now = leased.lease_until - 1
        assert await restarted.work_once() is None
        assert runner.prompts == []
        clock.now = leased.lease_until
        assert await restarted.work_once() is JobState.SUCCEEDED
        assert (await restarted.status(**_key())).results == (_NORTH,)
        assert runner.prompts == interrupted.prompts == [_PROMPTS[0]]

    asyncio.run(verify())


def test_each_unfinished_step_gets_three_attempts_before_failure() -> None:
    async def verify() -> None:
        clock = _Clock()
        interruptions = (asyncio.CancelledError() for _ in range(_MAX_ATTEMPTS))
        runner = _Runner(_NORTH, *interruptions)
        jobs = AgentJobs(store=_Store(), runner=runner, clock=clock)
        await jobs.submit(**_key(), prompts=_PROMPTS)
        assert await jobs.work_once() is JobState.QUEUED

        for attempt in range(1, _MAX_ATTEMPTS + 1):
            with pytest.raises(asyncio.CancelledError):
                await jobs.work_once()
            leased = await jobs.status(**_key())
            assert leased.attempts == attempt
            clock.now = leased.lease_until

        assert await jobs.work_once() is JobState.FAILED
        failed = await jobs.status(**_key())
        assert failed.state is JobState.FAILED
        assert failed.results == (_NORTH,)
        assert runner.prompts == [_PROMPTS[0]] + [_PROMPTS[1]] * _MAX_ATTEMPTS
        assert await jobs.work_once() is None

    asyncio.run(verify())
