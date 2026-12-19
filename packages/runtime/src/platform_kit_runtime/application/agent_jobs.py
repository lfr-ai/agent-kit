"""Run one leased step per invocation; the scheduler owns worker placement."""

import asyncio
from collections.abc import Callable
from dataclasses import replace
from time import time
from uuid import UUID

from platform_kit_runtime.core.agent_jobs import (
    DEFAULT_JOB_SECONDS,
    MAX_STEP_ATTEMPTS,
    AgentJob,
    AgentJobError,
    AgentJobStore,
    JobState,
)
from platform_kit_runtime.core.agents import AgentResult, AgentRoute, AgentRunner
from platform_kit_runtime.core.ai import AIError
from platform_kit_runtime.core.limits import MAX_REQUEST_TIMEOUT_SECONDS

_COMMIT_MARGIN_SECONDS = 30
_LEASE_SECONDS = int(MAX_REQUEST_TIMEOUT_SECONDS) + _COMMIT_MARGIN_SECONDS
_ACTIVE = frozenset({JobState.QUEUED, JobState.RUNNING})


def _now() -> int:
    return int(time())


def _finish(job: AgentJob, result: AgentResult | None) -> AgentJob:
    progress = replace(
        job, state=JobState.FAILED, lease_until=0, version=job.version + 1
    )
    if result is None:
        return progress
    results = (*job.results, result)
    if result.route is AgentRoute.REVIEW:
        state = JobState.REVIEW
    elif len(results) == len(job.prompts):
        state = JobState.SUCCEEDED
    else:
        state = JobState.QUEUED
    return replace(progress, state=state, results=results, attempts=0)


class AgentJobs:
    """Persist ordered read-only runs, fencing stale workers by snapshot version."""

    def __init__(
        self,
        *,
        store: AgentJobStore,
        runner: AgentRunner,
        clock: Callable[[], int] = _now,
    ) -> None:
        """Bind the atomic store, authorized read-only runner and UTC seconds clock."""
        self._store = store
        self._runner = runner
        self._clock = clock

    async def submit(
        self,
        *,
        job_id: UUID,
        tenant_id: str,
        subject_id: str,
        prompts: tuple[str, ...],
        timeout_seconds: int = DEFAULT_JOB_SECONDS,
    ) -> AgentJob:
        """Accept an immutable request or return its unchanged, owner-only replay."""
        if type(timeout_seconds) is not int:
            raise AgentJobError
        job = AgentJob(
            job_id=job_id,
            tenant_id=tenant_id,
            subject_id=subject_id,
            prompts=prompts,
            expires_at=self._clock() + timeout_seconds,
            timeout_seconds=timeout_seconds,
        )
        if await self._store.insert(job):
            return job
        current = await self.status(
            job_id=job_id, tenant_id=tenant_id, subject_id=subject_id
        )
        if current.prompts != prompts or current.timeout_seconds != timeout_seconds:
            raise AgentJobError
        return current

    async def status(
        self, *, job_id: UUID, tenant_id: str, subject_id: str
    ) -> AgentJob:
        """Return the snapshot only for its verified tenant and subject."""
        job = await self._store.get(job_id)
        if job is None or (tenant_id, subject_id) != (job.tenant_id, job.subject_id):
            raise AgentJobError
        return job

    async def cancel(
        self, *, job_id: UUID, tenant_id: str, subject_id: str
    ) -> AgentJob:
        """Fence a late worker or raise ``AgentJobError`` on a concurrent change."""
        job = await self.status(
            job_id=job_id, tenant_id=tenant_id, subject_id=subject_id
        )
        if job.state not in _ACTIVE:
            return job
        cancelled = replace(
            job, state=JobState.CANCELLED, lease_until=0, version=job.version + 1
        )
        if not await self._store.replace(cancelled, expected_version=job.version):
            raise AgentJobError
        return cancelled

    async def work_once(self) -> JobState | None:
        """Process one step, or return ``None`` if idle or another worker won.

        Worker cancellation propagates and leaves the lease for crash recovery.
        A provider failure ends the job rather than triggering an automatic retry.
        """
        now = self._clock()
        job = await self._store.ready(now=now)
        if job is None or job.state not in _ACTIVE:
            return None
        if job.lease_until > now:
            return None
        if now >= job.expires_at or job.attempts >= MAX_STEP_ATTEMPTS:
            return await self._publish(job, None)
        claimed = replace(
            job,
            state=JobState.RUNNING,
            version=job.version + 1,
            attempts=job.attempts + 1,
            lease_until=min(job.expires_at, now + _LEASE_SECONDS),
        )
        if not await self._store.replace(claimed, expected_version=job.version):
            return None
        return await self._execute(claimed)

    async def _execute(self, job: AgentJob) -> JobState | None:
        remaining = job.lease_until - self._clock()
        result = None
        if remaining > 0:
            try:
                async with asyncio.timeout(min(remaining, MAX_REQUEST_TIMEOUT_SECONDS)):
                    result = await self._runner.run(
                        prompt=job.prompts[len(job.results)]
                    )
            except (AIError, TimeoutError):
                result = None
        now = self._clock()
        if now >= job.expires_at:
            return await self._publish(job, None)
        if now >= job.lease_until:
            return None
        return await self._publish(job, result)

    async def _publish(
        self, job: AgentJob, result: AgentResult | None
    ) -> JobState | None:
        updated = _finish(job, result)
        if await self._store.replace(updated, expected_version=job.version):
            return updated.state
        return None
