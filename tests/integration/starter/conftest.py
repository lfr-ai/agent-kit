"""Session fixtures that share one template copy and its renders across modules."""

from collections.abc import Iterator
from pathlib import Path
import shutil
import subprocess

import pytest
from tests.integration.starter.rendering import (
    Renders,
    build_once,
    copy_template,
    shared_root,
)

_TIMEOUT_SECONDS = 180


@pytest.fixture(scope="session")
def template_source(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """Copy only generator sources once per session, without Git or local state."""
    # A short name keeps rendered paths under the Windows MAX_PATH limit.
    return build_once(shared_root(tmp_path_factory) / "src", copy_template)


@pytest.fixture(scope="session")
def renders(
    template_source: Path, tmp_path_factory: pytest.TempPathFactory
) -> Iterator[Renders]:
    """Share renders read-only and fail the session if a test modified one."""
    cache = Renders(template_source, shared_root(tmp_path_factory) / "r")
    yield cache
    mutated = cache.mutated()
    assert not mutated, f"Tests modified shared renders: {mutated}"


@pytest.fixture(scope="session")
def docker_compose() -> str:
    """Return the Docker executable, probed once; skip when Compose is unavailable."""
    docker = shutil.which("docker")
    if (
        docker is None
        or subprocess.run(  # noqa: S603 - fixed Compose availability probe
            [docker, "compose", "version"],
            capture_output=True,
            check=False,
            timeout=_TIMEOUT_SECONDS,
        ).returncode
    ):
        pytest.skip("Docker Compose is unavailable")
    return docker
