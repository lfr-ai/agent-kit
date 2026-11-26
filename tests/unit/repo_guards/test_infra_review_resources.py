"""Azure IaC selection guidance in the infrastructure review skill stays valid."""

from pathlib import Path
import re

import pytest
from scripts.checks.resources import _reachable
import yaml

_ROOT = Path(__file__).resolve().parents[3]
_PACKAGE = _ROOT / "packages/iac/.apm"
_INFRA = _PACKAGE / "skills/kit-infra-review"
_INSTRUCTIONS = _PACKAGE / "instructions"
_MAX_DESCRIPTION = 110
_MAX_BODY_LINES = 300
_FRONTMATTER = re.compile(r"\A---\n(?P<meta>.*?)\n---\n(?P<body>.*)\Z", re.DOTALL)


def _frontmatter(path: Path) -> tuple[dict[str, str], str]:
    match = _FRONTMATTER.match(path.read_text(encoding="utf-8"))
    assert match, f"{path.name} has no frontmatter"
    meta = yaml.safe_load(match["meta"])
    assert isinstance(meta, dict)
    return {str(key): str(value) for key, value in meta.items()}, match["body"]


def test_selection_procedure_is_an_on_demand_infra_review_reference() -> None:
    """Tool choice loads from the review skill instead of costing a description."""
    meta, body = _frontmatter(_INFRA / "SKILL.md")
    selection = (_INFRA / "references/iac-selection.md").resolve()

    assert selection in _reachable(_INFRA / "SKILL.md")
    assert not (_PACKAGE / "skills/kit-iac-selection").exists()
    assert set(meta) == {"name", "description", "license"}
    assert meta["name"] == _INFRA.name
    assert meta["license"] == "MIT"
    assert meta["description"].startswith("Use when")
    assert "\n" not in meta["description"]
    assert len(meta["description"]) <= _MAX_DESCRIPTION
    assert len(body.splitlines()) <= _MAX_BODY_LINES


def test_every_resource_is_reachable() -> None:
    reached = _reachable(_INFRA / "SKILL.md")
    resources = [
        path.resolve()
        for folder in ("references", "assets")
        for path in (_INFRA / folder).rglob("*")
        if path.is_file() and "__pycache__" not in path.parts
    ]

    assert [path for path in resources if path not in reached] == []


@pytest.mark.parametrize(
    "reference",
    sorted(
        path
        for path in (_INFRA / "references").glob("iac-*.md")
        if path.name != "iac-selection.md"
    ),
    ids=lambda path: path.name,
)
def test_references_cite_official_sources(reference: Path) -> None:
    text = reference.read_text(encoding="utf-8")
    sources = text.partition("\n## Sources\n")[2]

    assert sources, f"{reference.name} has no Sources section"
    links = re.findall(r"<(https?://[^>]+)>", sources)
    assert links
    assert all(link.startswith("https://") for link in links)
    assert "2026-10" in text


@pytest.mark.parametrize(
    "template",
    sorted((_INFRA / "assets/templates").glob("iac-*.md.template")),
    ids=lambda path: path.name,
)
def test_selection_templates_have_placeholders(template: Path) -> None:
    text = template.read_text(encoding="utf-8")

    assert text.startswith("# ")
    assert "<" in text
    assert "Facts verified on" in text


@pytest.mark.parametrize(
    "path",
    [
        _INFRA / "references/iac-decision-guide.md",
        _INFRA / "assets/templates/iac-tool-matrix.md.template",
        _INFRA / "assets/templates/iac-decision-record.md.template",
    ],
    ids=lambda path: path.name,
)
def test_selection_options_are_azure_iac(path: Path) -> None:
    text = path.read_text(encoding="utf-8")

    for option in ("Bicep", "Terraform", "AzureRM", "AzAPI"):
        assert option in text, option


def test_iac_instruction_is_narrow_and_within_budget() -> None:
    path = _INSTRUCTIONS / "kit-iac.instructions.md"
    meta, body = _frontmatter(path)
    scopes = meta["applyTo"].split(",")

    assert set(meta) == {"description", "applyTo"}
    assert "**" not in scopes
    assert "**/*" not in scopes
    assert {"**/*.bicep", "**/*.tf"} <= set(scopes)
    assert "`kit-infra-review`" in body.strip().splitlines()[-1]
