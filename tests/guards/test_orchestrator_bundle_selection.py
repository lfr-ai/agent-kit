"""The repository orchestrator exposes only workers from selected bundles."""

from pathlib import Path

import pytest
import yaml

from agent_kit.application.catalog import CatalogService
from agent_kit.infrastructure.catalog import FileCatalogAdapter

_ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.slow
def test_repository_coordinators_reach_selected_bundle_implementers() -> None:
    """The shared orchestrator delegates to implementers of selected bundles only."""
    snapshot = FileCatalogAdapter().load(_ROOT)

    def agents(profile: str) -> list[object]:
        plan = CatalogService().compose(snapshot, profile, (), ("copilot",))
        files = {item.relative_path: item.content for item in plan.files}
        content = files[".github/agents/kit-orchestrator.agent.md"].decode("utf-8")
        _, frontmatter, _ = content.split("---\n", 2)
        metadata = yaml.safe_load(frontmatter)
        assert isinstance(metadata, dict)
        workers = metadata["agents"]
        assert isinstance(workers, list)
        return workers

    shared = agents("shared")
    assert "kit-backend-implementer" not in shared
    assert {"kit-planner", "kit-deep-thinking"} <= set(shared)
    assert not {"kit-ddd", "kit-sdd"} & set(shared)
    assert {
        "kit-backend-implementer",
        "kit-contract-iac-lint",
        "kit-ddd",
        "kit-sdd",
    } <= set(agents("backend"))
    assert "kit-frontend-implementer" in agents("frontend")
    assert "kit-infra-reviewer" in agents("iac")
