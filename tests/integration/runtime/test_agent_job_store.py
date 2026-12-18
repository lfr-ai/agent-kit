"""Exercise the PostgreSQL statements and checkpoint codec without a live server."""

import asyncio
from dataclasses import replace
import json
import traceback
from unittest.mock import AsyncMock, MagicMock
from uuid import UUID

import pytest
from sqlalchemy.dialects import postgresql
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from platform_kit_runtime.agents import (
    AgentJob,
    AgentJobError,
    AgentResult,
    AgentRoute,
    JobState,
)
from platform_kit_runtime.ai import AIUsage
from platform_kit_runtime.database import PostgreSQLAgentJobStore

_PROMPT = "private job input"
_ANSWER = "private job output"
_RESULT = AgentResult(
    route=AgentRoute.AGENT,
    text=_ANSWER,
    tools=("word_count",),
    usage=AIUsage(input_tokens=4, output_tokens=2, total_tokens=6),
)
_JOB = AgentJob(
    job_id=UUID("11111111-1111-4111-8111-111111111111"),
    tenant_id="t",
    subject_id="s",
    prompts=(_PROMPT,),
    expires_at=1800000000,
)


def _store(session: AsyncMock) -> PostgreSQLAgentJobStore:
    sessions = MagicMock()
    sessions.begin.return_value.__aenter__.return_value = session
    return PostgreSQLAgentJobStore(sessions=sessions)


def _return_row(session: AsyncMock, row: dict[str, object] | None) -> None:
    result = MagicMock()
    result.mappings.return_value.one_or_none.return_value = row
    session.execute.return_value = result


def test_job_round_trip_and_stale_completion_fence() -> None:
    async def check() -> None:
        session = AsyncMock(spec=AsyncSession)
        store = _store(session)
        _return_row(session, {"job_id": _JOB.job_id})
        assert await store.insert(_JOB)
        statement = session.execute.call_args.args[0].compile(
            dialect=postgresql.dialect()
        )
        assert "ON CONFLICT" in str(statement)
        row = statement.params.copy()
        assert _PROMPT not in str(statement)
        claimed = replace(
            _JOB, state=JobState.RUNNING, version=1, attempts=1, lease_until=100
        )
        assert await store.replace(claimed, expected_version=0)
        finished = replace(
            _JOB, state=JobState.SUCCEEDED, results=(_RESULT,), version=2
        )
        _return_row(session, None)
        assert not await store.replace(finished, expected_version=1)
        commit = session.execute.call_args.args[0].compile(dialect=postgresql.dialect())
        condition = str(commit).partition(" WHERE ")[2]
        assert "agent_jobs.version =" in condition
        assert "lease_until >" in condition
        assert "clock_timestamp()" in condition
        assert _ANSWER not in str(commit)
        row.update(
            payload=json.loads(json.dumps(commit.params["payload"])),
            version=finished.version,
            state=finished.state.value,
            lease_until=0,
        )
        _return_row(session, row)
        assert await store.get(_JOB.job_id) == finished
        row["schema_version"] = 999
        with pytest.raises(AgentJobError):
            await store.get(_JOB.job_id)

    asyncio.run(check())


def test_driver_diagnostics_do_not_expose_stored_inputs() -> None:
    session = AsyncMock(spec=AsyncSession)
    session.execute.side_effect = SQLAlchemyError(_PROMPT)
    with pytest.raises(AgentJobError) as caught:
        asyncio.run(_store(session).insert(_JOB))
    assert _PROMPT not in "".join(traceback.format_exception(caught.value))


def test_recovery_selection_respects_the_database_clock() -> None:
    session = AsyncMock(spec=AsyncSession)
    _return_row(session, None)
    assert asyncio.run(_store(session).ready(now=_JOB.expires_at)) is None
    query = session.execute.call_args.args[0].compile(dialect=postgresql.dialect())
    assert "clock_timestamp()" in str(query).partition("WHERE ")[2]


def test_malformed_head_is_fenced_out_of_the_queue_without_erasing_it() -> None:
    async def check() -> None:
        session = AsyncMock(spec=AsyncSession)
        store = _store(session)
        _return_row(session, {"job_id": _JOB.job_id})
        assert await store.insert(_JOB)
        statement = session.execute.call_args.args[0].compile(
            dialect=postgresql.dialect()
        )
        row = statement.params.copy()
        _return_row(session, {**row, "payload": {}})
        with pytest.raises(AgentJobError):
            await store.ready(now=1)
        quarantine = session.execute.call_args.args[0].compile(
            dialect=postgresql.dialect()
        )
        write, _, condition = str(quarantine).partition(" WHERE ")
        assert write.startswith("UPDATE agent_jobs")
        assert "payload" not in write
        assert quarantine.params["state"] == JobState.FAILED.value
        assert "agent_jobs.version =" in condition
        assert "clock_timestamp()" in condition
        _return_row(session, row)
        assert await store.ready(now=1) == _JOB

    asyncio.run(check())
