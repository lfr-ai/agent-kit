"""Offline Copier and authorization contracts for internal agent jobs."""

from pathlib import Path
import subprocess
import sys

from copier import Settings
import pytest
from tests.integration.starter.rendering import Renders
from tests.integration.starter.test_services import (
    _AGENT_ANSWERS,
    _AGENT_ENV,
    _FEATURE_ENV,
    _TIMEOUT_SECONDS,
    _checked,
    _environment,
    _run,
)
import yaml

_ELIGIBLE = {**_AGENT_ANSWERS, "data": "postgresql"}
_ENABLED = {**_ELIGIBLE, "ai_jobs": True}
_JOB_MODULES = ["src/app/agent_jobs.py", "src/app/agent_worker.py"]


@pytest.mark.parametrize(
    ("answers", "enabled"),
    [(_ENABLED, True), (_ELIGIBLE, False), ({**_ELIGIBLE, "ai_jobs": False}, False)],
    ids=["enabled", "default", "disabled"],
)
def test_agent_jobs_and_worker_are_opt_in(
    renders: Renders, answers: dict[str, object], enabled: bool
) -> None:
    project = renders.shared(answers, settings=Settings())
    present = [name for name in _JOB_MODULES if (project / name).is_file()]
    assert present == (_JOB_MODULES if enabled else [])
    saved = yaml.safe_load(
        (project / ".copier-answers.yml").read_text(encoding="utf-8")
    )
    assert saved.get("ai_jobs") is enabled


@pytest.mark.parametrize("hidden", [False, True], ids=["explicit", "hidden-default"])
@pytest.mark.parametrize(
    ("overrides", "requirement"),
    [({"ai_agents": False}, "ai_agents"), ({"data": "none"}, "postgresql")],
    ids=["without-agents", "without-postgresql"],
)
def test_agent_jobs_require_both_agents_and_postgresql(
    renders: Renders, overrides: dict[str, object], requirement: str, hidden: bool
) -> None:
    answers = {**_ELIGIBLE, **overrides}
    if not hidden:
        answers["ai_jobs"] = True
    settings = Settings(defaults={"ai_jobs": True} if hidden else {})
    with pytest.raises(ValueError, match=requirement):
        renders.shared(answers, settings=settings)


_HANDLER_PROBE = """
import asyncio
from unittest.mock import patch
from uuid import UUID

from fastapi import Request
import pytest
from platform_kit_runtime.identity import (
    AuthenticationRequiredError, BearerGuard, DependencyUnavailableError,
    PermissionDeniedError, Principal,
)

owner = {
    "tenant_id": "55555555-5555-4555-8555-555555555555",
    "subject_id": "66666666-6666-4666-8666-666666666666",
}

class Validator:
    async def validate(self, *, token, audience):
        if token == "invalid":
            raise AuthenticationRequiredError
        if token == "unavailable":
            raise DependencyUnavailableError
        scopes = {
            "access-only": {"access"},
            "role-only": {"access"},
            "agent-only": {"Agent.Run"},
            "authorized": {"access", "Agent.Run"},
        }[token]
        return Principal(
            **owner, scopes=frozenset(scopes),
            roles=frozenset({"Agent.Run"}) if token == "role-only" else frozenset(),
        )

class Jobs:
    def __init__(self):
        self.received = []
        self.result = object()

    async def submit(self, **kwargs):
        self.received.append(("submit", kwargs))
        return self.result

    async def status(self, **kwargs):
        self.received.append(("status", kwargs))
        return self.result

    async def cancel(self, **kwargs):
        self.received.append(("cancel", kwargs))
        return self.result

async def check():
    from app.agent_jobs import agent_job_status, cancel_agent_job, submit_agent_job
    from app.main import app
    from app.settings import load_settings

    paths = set(app.openapi()["paths"])
    assert paths == {"/health/live", "/health/ready", "/technical/identity"}, paths
    app.state.bearer_guard = BearerGuard(
        config=load_settings().identity_config(), validator=Validator(),
        scopes=frozenset({"access"}), roles=frozenset(),
    )

    def request(token):
        headers = [(b"x-tenant-id", b"forged"), (b"x-subject-id", b"forged")]
        if token:
            headers.append((b"authorization", f"Bearer {token}".encode()))
        return Request({"type": "http", "app": app, "headers": headers})

    job_id = UUID("44444444-4444-4444-8444-444444444444")
    prompts = ("Keep  both prompts.", "  Preserve order and whitespace.  ")
    for handler, operation, extra in (
        (submit_agent_job, "submit", {"prompts": prompts}),
        (agent_job_status, "status", {}),
        (cancel_agent_job, "cancel", {}),
    ):
        jobs = Jobs()
        app.state.agent_jobs = jobs
        arguments = {"job_id": job_id, **extra}
        for token, error in (
            (None, AuthenticationRequiredError),
            ("invalid", AuthenticationRequiredError),
            ("unavailable", DependencyUnavailableError),
            ("agent-only", PermissionDeniedError),
            ("access-only", PermissionDeniedError),
            ("role-only", PermissionDeniedError),
        ):
            with pytest.raises(error):
                await handler(request(token), **arguments)
            assert not jobs.received, (operation, token, jobs.received)

        for field in arguments:
            keywords = arguments.copy()
            positional = keywords.pop(field)
            with pytest.raises(TypeError):
                await handler(request("authorized"), positional, **keywords)
        for field in ("tenant_id", "subject_id"):
            with pytest.raises(TypeError):
                await handler(request("authorized"), **arguments, **{field: "forged"})

        result = await handler(request("authorized"), **arguments)
        expected = (operation, {**arguments, **owner})
        assert jobs.received == [expected], (expected, jobs.received)
        assert result is jobs.result, operation

def no_network(*args, **kwargs):
    raise AssertionError("Agent job handlers attempted network access")

with asyncio.Runner() as loop:
    loop.get_loop()
    with patch("socket.socket.connect", no_network), patch("socket.getaddrinfo", no_network):
        loop.run(check())
"""


def test_internal_job_handlers_require_api_and_delegated_scope_before_dispatch(
    renders: Renders,
) -> None:
    postgres = {
        key: value
        for key, value in _FEATURE_ENV.items()
        if key.startswith("APP_POSTGRES_")
    }
    _run(
        project=renders.shared(_ENABLED, settings=Settings()),
        code=_HANDLER_PROBE,
        **_AGENT_ENV,
        **postgres,
    )


def test_agent_jobs_render_passes_its_own_checks_offline(
    renders: Renders, tmp_path: Path
) -> None:
    project = renders.copy(_ENABLED, tmp_path / "app", settings=Settings())
    environment = _environment(PYTEST_DEBUG_TEMPROOT=str(project))
    for arguments in (
        ["ruff", "format", "--check", "--no-cache", *_JOB_MODULES, "tests"],
        ["ruff", "check", "--no-cache", *_JOB_MODULES, "tests"],
        ["ty", "check", "--python", sys.executable, "src"],
        ["pytest", "-q", "-x", "-p", "no:cacheprovider", "tests"],
    ):
        result = subprocess.run(  # noqa: S603 - fixed offline Ruff and pytest arguments
            [sys.executable, "-m", *arguments],
            cwd=project,
            env=environment,
            capture_output=True,
            text=True,
            check=False,
            timeout=_TIMEOUT_SECONDS,
        )
        _checked(result, " ".join(arguments))
