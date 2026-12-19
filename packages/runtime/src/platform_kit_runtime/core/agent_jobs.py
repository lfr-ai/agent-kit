"""Versioned, owner-scoped checkpoints for an ordered set of read-only runs."""

from dataclasses import dataclass, field
from enum import StrEnum, auto, unique
from typing import Final, Protocol
from uuid import UUID

from platform_kit_runtime.core.agents import (
    MAX_PROMPT_CHARS,
    AgentResult,
    AgentRoute,
    is_agent_text,
)
from platform_kit_runtime.core.validation import is_int_in_range, is_nonblank

DEFAULT_JOB_SECONDS: Final[int] = 3600
MAX_STEP_ATTEMPTS: Final[int] = 3
_MAX_JOB_SECONDS = 86_400
_MAX_STEPS = 32


class AgentJobError(Exception):
    """Reject an invalid, missing, inaccessible or conflicting checkpoint."""

    def __init__(self) -> None:
        """Avoid revealing the job's existence, owner or payload."""
        super().__init__("Agent job is invalid or unavailable.")


@unique
class JobState(StrEnum):
    """Only queued jobs and expired running leases are eligible for work."""

    QUEUED = auto()
    RUNNING = auto()
    SUCCEEDED = auto()
    FAILED = auto()
    REVIEW = auto()
    CANCELLED = auto()


def _valid_prompt(value: str) -> bool:
    return is_agent_text(value) and len(value) <= MAX_PROMPT_CHARS


@dataclass(frozen=True, slots=True, kw_only=True)
class AgentJob:
    """Immutable snapshot. Times are UTC epoch seconds; attempts are per step."""

    job_id: UUID
    tenant_id: str = field(repr=False)
    subject_id: str = field(repr=False)
    prompts: tuple[str, ...] = field(repr=False)
    expires_at: int
    timeout_seconds: int = DEFAULT_JOB_SECONDS
    state: JobState = JobState.QUEUED
    results: tuple[AgentResult, ...] = field(default=(), repr=False)
    version: int = 0
    attempts: int = 0
    lease_until: int = 0

    def __post_init__(self) -> None:
        """Reject unusable submissions and inconsistent persisted checkpoints."""
        if not isinstance(self.job_id, UUID) or not isinstance(self.state, JobState):
            raise AgentJobError
        if not is_nonblank(self.tenant_id) or not is_nonblank(self.subject_id):
            raise AgentJobError
        if not is_int_in_range(self.timeout_seconds, low=1, high=_MAX_JOB_SECONDS):
            raise AgentJobError
        if (
            not isinstance(self.prompts, tuple)
            or not 1 <= len(self.prompts) <= _MAX_STEPS
        ):
            raise AgentJobError
        if not all(map(_valid_prompt, self.prompts)):
            raise AgentJobError
        self._validate_lease()
        self._validate_progress()

    def _validate_lease(self) -> None:
        counters = (self.version, self.lease_until, self.expires_at)
        if any(type(value) is not int or value < 0 for value in counters):
            raise AgentJobError
        if not is_int_in_range(self.attempts, low=0, high=MAX_STEP_ATTEMPTS):
            raise AgentJobError
        if (self.state is JobState.RUNNING) != (self.lease_until > 0):
            raise AgentJobError
        if self.lease_until > self.expires_at:
            raise AgentJobError

    def _validate_progress(self) -> None:
        if not isinstance(self.results, tuple) or len(self.results) > len(self.prompts):
            raise AgentJobError
        if not all(isinstance(result, AgentResult) for result in self.results):
            raise AgentJobError
        if any(item.route is AgentRoute.REVIEW for item in self.results[:-1]):
            raise AgentJobError
        review = bool(self.results) and self.results[-1].route is AgentRoute.REVIEW
        if review != (self.state is JobState.REVIEW):
            raise AgentJobError
        complete = len(self.results) == len(self.prompts) and not review
        if complete != (self.state is JobState.SUCCEEDED):
            raise AgentJobError


class AgentJobStore(Protocol):
    """Durable, atomic operations; never hold a transaction over inference."""

    async def insert(self, job: AgentJob) -> bool:
        """Insert only if the job ID is unused."""
        ...

    async def get(self, job_id: UUID) -> AgentJob | None:
        """Read one committed snapshot."""
        ...

    async def ready(self, *, now: int) -> AgentJob | None:
        """Find a queued job or an expired lease, without claiming it."""
        ...

    async def replace(self, job: AgentJob, *, expected_version: int) -> bool:
        """Publish only if the expected version is still current."""
        ...
