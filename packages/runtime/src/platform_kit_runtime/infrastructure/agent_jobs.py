"""PostgreSQL job checkpoints; only an operator migration installs the table."""

from collections.abc import Mapping
from contextlib import AbstractAsyncContextManager
from typing import Final, Protocol, override
from uuid import UUID

import asyncpg
from sqlalchemy import (
    BigInteger,
    Column,
    ColumnElement,
    Executable,
    Identity,
    Integer,
    MetaData,
    Table,
    Text,
    Uuid,
    and_,
    extract,
    func,
    or_,
    select,
    update,
)
from sqlalchemy.dialects.postgresql import JSONB, insert
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from platform_kit_runtime.core.agent_jobs import AgentJob, AgentJobError, JobState
from platform_kit_runtime.core.agents import AgentResult, AgentRoute
from platform_kit_runtime.core.ai import AIProtocolError, AIUsage
from platform_kit_runtime.core.database import DatabaseError
from platform_kit_runtime.infrastructure.database import NAMING_CONVENTION

AGENT_JOB_METADATA: Final[MetaData] = MetaData(
    naming_convention=dict(NAMING_CONVENTION)
)
_SCHEMA_VERSION = 1
_JOBS = Table(
    "agent_jobs",
    AGENT_JOB_METADATA,
    Column("job_id", Uuid, primary_key=True),
    Column("queue_order", BigInteger, Identity(always=True), index=True),
    Column("schema_version", Integer, nullable=False),
    Column("version", BigInteger, nullable=False),
    Column("state", Text, nullable=False),
    Column("lease_until", BigInteger, nullable=False),
    Column("payload", JSONB, nullable=False),
)
_C = _JOBS.c
_DATABASE_TIME = extract("epoch", func.clock_timestamp())


def _eligible(now: int | ColumnElement[int]) -> ColumnElement[bool]:
    queued = _C.state == JobState.QUEUED.value
    expired = and_(_C.state == JobState.RUNNING.value, _C.lease_until <= now)
    return or_(queued, expired)


class _Sessions(Protocol):
    def begin(self) -> AbstractAsyncContextManager[AsyncSession, None]:
        """Open a session and commit or roll back its transaction on exit."""
        ...


class _Payload(dict[str, object]):
    @override
    def __repr__(self) -> str:
        return "<private job payload>"


def _object(value: object, *fields: str) -> dict[str, object]:
    if not isinstance(value, dict) or value.keys() != set(fields):
        raise AgentJobError
    return value


def _number(value: object) -> int:
    if type(value) is not int or value < 0:
        raise AgentJobError
    return value


def _text(value: object) -> str:
    if not isinstance(value, str) or not value.strip() or "\0" in value:
        raise AgentJobError
    return value


def _array(value: object) -> list[object]:
    if not isinstance(value, list):
        raise AgentJobError
    return value


def _result(value: object) -> AgentResult:
    data = _object(value, "route", "text", "tools", "usage")
    counts = _object(data["usage"], "input_tokens", "output_tokens", "total_tokens")
    usage = AIUsage(
        input_tokens=_number(counts["input_tokens"]),
        output_tokens=_number(counts["output_tokens"]),
        total_tokens=_number(counts["total_tokens"]),
    )
    route = _text(data["route"])
    text = data["text"]
    if route not in AgentRoute:
        raise AgentJobError
    try:
        return AgentResult(
            route=AgentRoute(route),
            text=None if text is None else _text(text),
            tools=tuple(map(_text, _array(data["tools"]))),
            usage=usage,
        )
    except AIProtocolError as error:
        raise AgentJobError from error


def _result_data(result: AgentResult) -> dict[str, object]:
    usage = result.usage
    return {
        "route": result.route.value,
        "text": result.text,
        "tools": list(result.tools),
        "usage": {
            "input_tokens": usage.input_tokens,
            "output_tokens": usage.output_tokens,
            "total_tokens": usage.total_tokens,
        },
    }


def _values(job: AgentJob) -> dict[str, object]:
    return {
        "version": job.version,
        "state": job.state.value,
        "lease_until": job.lease_until,
        "payload": _Payload(
            tenant_id=job.tenant_id,
            subject_id=job.subject_id,
            prompts=list(job.prompts),
            expires_at=job.expires_at,
            timeout_seconds=job.timeout_seconds,
            attempts=job.attempts,
            results=[_result_data(result) for result in job.results],
        ),
    }


def _row(value: object, job_id: UUID | None) -> Mapping[str, object] | None:
    if value is None:
        return None
    if not isinstance(value, Mapping):
        raise AgentJobError
    if job_id is not None and value.get("job_id") != job_id:
        raise AgentJobError
    return value


def _decode(row: Mapping[str, object] | None) -> AgentJob | None:
    if row is None:
        return None
    if _number(row.get("schema_version")) != _SCHEMA_VERSION:
        raise AgentJobError
    job_id, state = row.get("job_id"), _text(row.get("state"))
    if not isinstance(job_id, UUID) or state not in JobState:
        raise AgentJobError
    data = _object(
        row.get("payload"),
        "tenant_id",
        "subject_id",
        "prompts",
        "expires_at",
        "timeout_seconds",
        "attempts",
        "results",
    )
    return AgentJob(
        job_id=job_id,
        state=JobState(state),
        version=_number(row.get("version")),
        lease_until=_number(row.get("lease_until")),
        tenant_id=_text(data["tenant_id"]),
        subject_id=_text(data["subject_id"]),
        prompts=tuple(map(_text, _array(data["prompts"]))),
        expires_at=_number(data["expires_at"]),
        timeout_seconds=_number(data["timeout_seconds"]),
        attempts=_number(data["attempts"]),
        results=tuple(map(_result, _array(data["results"]))),
    )


class PostgreSQLAgentJobStore:
    """Use one transaction per operation; invalid data or I/O raises ``AgentJobError``."""

    def __init__(self, *, sessions: _Sessions) -> None:
        """Bind the caller's async sessionmaker, ``sessions=database.sessions``."""
        self._sessions = sessions

    async def _one(
        self, statement: Executable, *, job_id: UUID | None = None
    ) -> Mapping[str, object] | None:
        try:
            async with self._sessions.begin() as session:
                result = await session.execute(statement)
                return _row(result.mappings().one_or_none(), job_id)
        except (
            SQLAlchemyError,
            asyncpg.PostgresError,
            asyncpg.InterfaceError,
            DatabaseError,
            OSError,
            ValueError,
            OverflowError,
        ):
            failure = AgentJobError()
        # Raise outside the handler so bound payloads cannot survive in the chain.
        raise failure from DatabaseError()

    async def insert(self, job: AgentJob) -> bool:
        """Insert ``job``; return false on UUID conflict or raise ``AgentJobError`` on invalid data."""
        statement = (
            insert(_JOBS)
            .values(job_id=job.job_id, schema_version=_SCHEMA_VERSION, **_values(job))
            .on_conflict_do_nothing(index_elements=[_C.job_id])
            .returning(_C.job_id)
        )
        return await self._one(statement, job_id=job.job_id) is not None

    async def get(self, job_id: UUID) -> AgentJob | None:
        """Read ``job_id`` or return ``None``; incompatible rows raise ``AgentJobError``."""
        if not isinstance(job_id, UUID):
            raise AgentJobError
        statement = select(_JOBS).where(_C.job_id == job_id)
        return _decode(await self._one(statement, job_id=job_id))

    async def ready(self, *, now: int) -> AgentJob | None:
        """Select work eligible on both clocks; quarantine malformed rows and raise."""
        statement = (
            select(_JOBS)
            .where(
                _C.schema_version == _SCHEMA_VERSION,
                _eligible(func.least(_number(now), _DATABASE_TIME)),
            )
            .order_by(_C.queue_order)
            .limit(1)
        )
        row = await self._one(statement)
        if row is None:
            return None
        try:
            return _decode(row)
        except AgentJobError:
            # Preserve the bad payload for investigation without starving later jobs.
            quarantine = (
                update(_JOBS)
                .where(
                    _C.job_id == row["job_id"],
                    _C.schema_version == _SCHEMA_VERSION,
                    _C.version == row["version"],
                    _eligible(_DATABASE_TIME),
                )
                .values(
                    state=JobState.FAILED.value, lease_until=0, version=_C.version + 1
                )
                .returning(_C.job_id)
            )
            await self._one(quarantine)
            raise

    async def replace(self, job: AgentJob, *, expected_version: int) -> bool:
        """Publish the next version or return false on a lost race or expired lease.

        ``job`` must advance ``expected_version`` by one or ``AgentJobError``
        is raised. PostgreSQL checks eligibility at claim time and the lease
        at result publication. Cancellation and expiry failure need no live lease.
        """
        if job.version != _number(expected_version) + 1:
            raise AgentJobError
        statement = update(_JOBS).where(
            _C.job_id == job.job_id,
            _C.schema_version == _SCHEMA_VERSION,
            _C.version == expected_version,
        )
        if job.state is JobState.RUNNING:
            statement = statement.where(
                _eligible(_DATABASE_TIME), job.lease_until > _DATABASE_TIME
            )
        elif job.state in (JobState.QUEUED, JobState.SUCCEEDED, JobState.REVIEW):
            statement = statement.where(
                _C.state == JobState.RUNNING.value, _C.lease_until > _DATABASE_TIME
            )
        write = statement.values(_values(job)).returning(_C.job_id)
        return await self._one(write, job_id=job.job_id) is not None
