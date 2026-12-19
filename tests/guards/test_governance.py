"""Negative contracts for account-neutral open-source governance and CI."""

import json
import os
from pathlib import Path
import re
import subprocess
import sys

import pytest
from scripts.checks.governance import check, publication_blockers
import yaml

_FILES = (
    ".github/CODEOWNERS",
    ".github/maintainers.json",
    ".github/workflows/toolkit-ci.yml",
    ".github/workflows/toolkit-pr-title.yml",
    ".github/workflows/toolkit-release.yml",
    ".github/workflows/security-codeql.yml",
    ".github/workflows/security-dependency-audit.yml",
    ".github/workflows/security-dependency-review.yml",
    ".github/workflows/security-scorecard.yml",
    ".github/workflows/dependabot-auto-merge.yml",
    ".github/workflows/delivery-python-ci.yml",
    ".github/workflows/delivery-bun-ci.yml",
    ".github/workflows/delivery-bicep-check.yml",
    ".github/workflows/delivery-terraform-check.yml",
    ".github/workflows/delivery-azure-deploy.yml",
    ".github/workflows/delivery-existing-container-app.yml",
    "packages/delivery/actions/python-check/action.yml",
    ".github/rulesets/main.json",
    ".github/rulesets/main-checks.json",
    ".github/rulesets/release-tags.json",
    ".github/ISSUE_TEMPLATE/bug.yml",
    ".github/ISSUE_TEMPLATE/capability-change.yml",
    ".github/ISSUE_TEMPLATE/feature.yml",
    ".github/ISSUE_TEMPLATE/config.yml",
    ".github/labels.yml",
    ".github/release.yml",
    ".github/dependabot.yml",
    "GOVERNANCE.md",
    "SUPPORT.md",
    "SECURITY.md",
    "CODE_OF_CONDUCT.md",
    "CONTRIBUTING.md",
)
_SOURCE = Path(__file__).resolve().parents[2]


@pytest.fixture
def governed_root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Build a synthetic approved ownership configuration without real accounts."""
    monkeypatch.delenv("GITHUB_REPOSITORY", raising=False)
    for relative in _FILES:
        target = tmp_path / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes((_SOURCE / relative).read_bytes())
    (tmp_path / ".github/maintainers.json").write_text(
        json.dumps(
            {
                "schema_version": 1,
                "repository": "example-owner/agent-kit",
                "owners": ["@example-owner"],
                "security_contact": "https://example.org/security-contact",
                "conduct_contact": "https://example.org/conduct-contact",
            }
        ),
        encoding="utf-8",
    )
    (tmp_path / ".github/CODEOWNERS").write_text("* @example-owner\n", encoding="utf-8")
    intake = tmp_path / ".github/ISSUE_TEMPLATE/config.yml"
    intake.write_text(
        intake.read_text(encoding="utf-8").replace(
            "lfr-ai/agent-kit", "example-owner/agent-kit"
        ),
        encoding="utf-8",
    )
    return tmp_path


def test_approved_governance_contract_passes(governed_root: Path) -> None:
    """Known owners and least-privilege workflows satisfy local contracts."""
    assert check(governed_root) == []
    assert publication_blockers(governed_root) == []


@pytest.mark.parametrize(
    ("before", "after"),
    [
        (
            "uses: $/packages/delivery/actions/python-check",
            "uses: ./packages/delivery/actions/python-check",
        ),
        (
            "uses: $/packages/delivery/actions/python-check",
            "uses: $/packages/delivery/actions/python-check@main",
        ),
        (
            "uses: $/packages/delivery/actions/python-check",
            "uses: $/packages/delivery/actions/unreviewed",
        ),
        (
            "uses: $/packages/delivery/actions/python-check",
            "if: false\n        uses: $/packages/delivery/actions/python-check",
        ),
        (
            "uses: $/packages/delivery/actions/python-check",
            "continue-on-error: true\n        uses: $/packages/delivery/actions/python-check",
        ),
        ('uv-version: "0.13.8"', 'uv-version: "0.13.8"\n          task: help'),
    ],
)
def test_toolkit_delivery_check_cannot_be_retargeted_or_skipped(
    governed_root: Path, before: str, after: str
) -> None:
    path = governed_root / ".github/workflows/toolkit-ci.yml"
    text = path.read_text(encoding="utf-8")
    assert before in text
    path.write_text(text.replace(before, after, 1), encoding="utf-8")
    assert check(governed_root)


def test_source_bound_action_is_itself_inspected(governed_root: Path) -> None:
    path = governed_root / "packages/delivery/actions/python-check/action.yml"
    text = path.read_text(encoding="utf-8")
    path.write_text(
        re.sub(r"(astral-sh/setup-uv@)[0-9a-f]{40}", r"\1main", text),
        encoding="utf-8",
    )
    assert any("immutable full commit SHA" in item for item in check(governed_root))


def test_missing_source_bound_action_fails(governed_root: Path) -> None:
    (governed_root / "packages/delivery/actions/python-check/action.yml").unlink()
    assert any("Python check action: missing" in item for item in check(governed_root))


@pytest.mark.parametrize(
    "name",
    [
        "delivery-python-ci.yml",
        "delivery-bun-ci.yml",
        "delivery-bicep-check.yml",
        "delivery-terraform-check.yml",
        "delivery-azure-deploy.yml",
        "delivery-existing-container-app.yml",
    ],
)
@pytest.mark.parametrize(
    ("before", "after", "message"),
    [
        ("on:\n", "on:\n  push:\n", "workflow_call"),
        ("contents: read", "contents: write", "root permissions"),
        (
            "  workflow_call:\n",
            "  workflow_call:\n    secrets:\n      token:\n        required: false\n",
            "must not declare secrets",
        ),
    ],
)
def test_delivery_checks_remain_reusable_and_unprivileged(
    governed_root: Path, name: str, before: str, after: str, message: str
) -> None:
    path = governed_root / ".github/workflows" / name
    content = path.read_text(encoding="utf-8")
    assert before in content
    path.write_text(content.replace(before, after, 1), encoding="utf-8")
    assert any(message in item for item in check(governed_root))


_DEPLOY_LOGIN = "          subscription-id: ${{ vars.AZURE_SUBSCRIPTION_ID }}\n"


@pytest.mark.parametrize(
    ("before", "after", "message"),
    [
        pytest.param(
            "      actions: read\n",
            "      actions: read\n      id-token: write\n",
            "job preflight has unapproved permissions",
            id="preflight-oidc",
        ),
        pytest.param(
            "      contents: read\n      id-token: write\n",
            "      contents: write\n      id-token: write\n",
            "job plan has unapproved permissions",
            id="plan-write",
        ),
        pytest.param(
            "  group: delivery-azure-deploy-${{ inputs.environment }}\n",
            "  group: delivery-azure-deploy\n",
            "queue per environment",
            id="global-concurrency",
        ),
        pytest.param(
            "  group: delivery-azure-deploy-${{ inputs.environment }}\n",
            "  group: delivery-azure-deploy-${{ inputs.environment }}\n"
            "  cancel-in-progress: true\n",
            "without cancelling",
            id="cancel-in-progress",
        ),
        pytest.param(
            _DEPLOY_LOGIN,
            _DEPLOY_LOGIN + "          creds: ${{ secrets.AZURE_CREDENTIALS }}\n",
            "OIDC",
            id="login-credentials",
        ),
        pytest.param(
            '      ARM_USE_OIDC: "true"\n',
            "      ARM_CLIENT_SECRET: ${{ secrets.ARM_CLIENT_SECRET }}\n",
            "OIDC",
            id="terraform-client-secret",
        ),
        pytest.param(
            "      - name: Require a reviewed environment\n",
            "      - name: Require a reviewed environment\n        if: false\n",
            "verify reviewers",
            id="skipped-reviewer-check",
        ),
        pytest.param(
            "    timeout-minutes: 5\n",
            "    timeout-minutes: 5\n    environment: ${{ inputs.environment }}\n",
            "verify reviewers",
            id="preflight-environment",
        ),
        pytest.param(
            "      deployment: false\n",
            "",
            "without a deployment record",
            id="preview-deployment",
        ),
        pytest.param(
            "    needs: [preflight, plan]\n",
            "    needs: preflight\n",
            "apply must follow the preview",
            id="apply-without-preview",
        ),
        pytest.param(
            "    environment: ${{ inputs.environment }}\n    permissions:",
            "    permissions:",
            "apply must follow the preview",
            id="apply-without-environment",
        ),
        pytest.param(
            "          retention-days: 1\n",
            "          retention-days: 90\n",
            "retention-days: 1",
            id="artifact-retention",
        ),
        pytest.param(
            "          if-no-files-found: error\n",
            "          if-no-files-found: warn\n",
            "reviewed name and path",
            id="artifact-missing-files",
        ),
        pytest.param(
            "    needs: [preflight, plan]\n",
            "    needs: [preflight, plan]\n    continue-on-error: true\n",
            "no failure is ignored",
            id="ignored-failure",
        ),
        pytest.param(
            "on:\n  workflow_call:\n",
            "on:\n  pull_request_target:\n  workflow_call:\n",
            "pull_request_target",
            id="privileged-trigger",
        ),
    ],
)
def test_deploy_workflow_stays_oidc_only_and_preview_gated(
    governed_root: Path, before: str, after: str, message: str
) -> None:
    """Each deploy safety property is enforced by the reviewed contract."""
    path = governed_root / ".github/workflows/delivery-azure-deploy.yml"
    content = path.read_text(encoding="utf-8")
    assert before in content
    path.write_text(content.replace(before, after, 1), encoding="utf-8")
    assert any(message in item for item in check(governed_root))


def test_unassigned_owner_blocks_publication(governed_root: Path) -> None:
    """An empty CODEOWNERS file cannot be described as a publication-ready setup."""
    (governed_root / ".github/CODEOWNERS").write_text(
        "# Ownership not assigned.\n", encoding="utf-8"
    )

    assert any("CODEOWNERS" in item for item in check(governed_root))
    assert any("CODEOWNERS" in item for item in publication_blockers(governed_root))


def test_local_prepublication_setup_is_explicit_not_a_fake_owner(
    governed_root: Path,
) -> None:
    """No profile is inferred when publication identity is unconfigured."""
    config = governed_root / ".github/maintainers.json"
    value = json.loads(config.read_text(encoding="utf-8"))
    value.update(
        repository=None, owners=[], security_contact=None, conduct_contact=None
    )
    config.write_text(json.dumps(value), encoding="utf-8")
    (governed_root / ".github/CODEOWNERS").write_text(
        "# Assign approved owners before publication.\n", encoding="utf-8"
    )

    assert check(governed_root) == []
    assert len(publication_blockers(governed_root)) >= 3


@pytest.mark.parametrize(
    "change",
    [
        "uses: actions/checkout@main",
        "run: echo ${{ github.event.pull_request.title }}",
        "uses: ./.github/actions/unreviewed",
    ],
)
def test_unreviewed_ci_surface_is_rejected(governed_root: Path, change: str) -> None:
    """Mutable action pins and direct expression interpolation cannot silently enter CI."""
    path = governed_root / ".github/workflows/toolkit-ci.yml"
    text = path.read_text(encoding="utf-8")
    insertion = f"      - {change}\n"
    marker = "      - name: Same check-only gate as task verify"
    assert marker in text
    path.write_text(text.replace(marker, insertion + marker), encoding="utf-8")

    assert check(governed_root)


def test_untrusted_trigger_is_rejected(governed_root: Path) -> None:
    """Privileged PR execution is not an accepted verification trigger."""
    path = governed_root / ".github/workflows/toolkit-ci.yml"
    path.write_text(
        path.read_text(encoding="utf-8").replace(
            "  pull_request:", "  pull_request_target:"
        ),
        encoding="utf-8",
    )

    assert any("pull_request_target" in item for item in check(governed_root))


def test_release_needs_manual_environment_gate(governed_root: Path) -> None:
    """A tag alone cannot silently become an unprotected release write."""
    path = governed_root / ".github/workflows/toolkit-release.yml"
    path.write_text(
        path.read_text(encoding="utf-8").replace("    environment: release\n", ""),
        encoding="utf-8",
    )

    assert any("environment" in item for item in check(governed_root))


def test_expanded_release_permission_is_rejected(governed_root: Path) -> None:
    """A publishing job cannot acquire arbitrary additional token permissions."""
    path = governed_root / ".github/workflows/toolkit-release.yml"
    path.write_text(
        path.read_text(encoding="utf-8").replace(
            "      contents: write", "      issues: write\n      contents: write"
        ),
        encoding="utf-8",
    )

    assert any("permissions" in item for item in check(governed_root))


def test_release_cannot_omit_the_tag_validation(governed_root: Path) -> None:
    """Reusing verification without passing the tag would skip version readiness."""
    path = governed_root / ".github/workflows/toolkit-release.yml"
    path.write_text(
        path.read_text(encoding="utf-8").replace(
            "      release-tag: ${{ github.ref_name }}\n", ""
        ),
        encoding="utf-8",
    )

    assert any("tag" in item for item in check(governed_root))


def test_release_cannot_automatically_publish_stable_artifacts(
    governed_root: Path,
) -> None:
    """The early-adoption release contract requires an operator-reviewed draft."""
    path = governed_root / ".github/workflows/toolkit-release.yml"
    path.write_text(
        path.read_text(encoding="utf-8").replace("--draft ", ""),
        encoding="utf-8",
    )

    assert any("draft" in item for item in check(governed_root))


def test_release_attestation_must_cover_checksums_and_stay_pinned(
    governed_root: Path,
) -> None:
    """Provenance cannot silently drop SHA256SUMS or float to a mutable ref."""
    path = governed_root / ".github/workflows/toolkit-release.yml"
    original = path.read_text(encoding="utf-8")
    assert not any("attest" in item for item in check(governed_root))
    assert "            artifacts/SHA256SUMS\n" in original

    path.write_text(
        original.replace("            artifacts/SHA256SUMS\n", ""), encoding="utf-8"
    )
    assert any("attest-build-provenance" in item for item in check(governed_root))

    step = original.split("actions/attest-build-provenance@")[1].split(" ")[0]
    path.write_text(original.replace(step, "v4"), encoding="utf-8")
    assert any("attest-build-provenance" in item for item in check(governed_root))

    path.write_text(
        original.replace("actions/attest-build-provenance@", "actions/other@"),
        encoding="utf-8",
    )
    assert any("attest-build-provenance" in item for item in check(governed_root))


@pytest.mark.parametrize(
    "bypass",
    ["        if: false\n", "        continue-on-error: true\n"],
    ids=["skipped", "allowed-to-fail"],
)
def test_release_attestation_cannot_be_skipped_or_allowed_to_fail(
    governed_root: Path, bypass: str
) -> None:
    """A present but non-enforcing attest step would publish unattested assets."""
    path = governed_root / ".github/workflows/toolkit-release.yml"
    anchor = "      - name: Attest the verified workflow artifacts\n"
    original = path.read_text(encoding="utf-8")
    assert anchor in original

    path.write_text(original.replace(anchor, anchor + bypass), encoding="utf-8")

    assert any("attest-build-provenance" in item for item in check(governed_root))


def test_release_cannot_upload_an_unattested_asset(governed_root: Path) -> None:
    """Every file handed to the draft release must also be an attested subject."""
    path = governed_root / ".github/workflows/toolkit-release.yml"
    # Mutate one layout-independent span so line wrapping keeps the test meaningful.
    anchor = "artifacts/*.zip artifacts/SHA256SUMS"
    original = path.read_text(encoding="utf-8")
    assert original.count(anchor) == 1
    assert not any("attest" in item for item in check(governed_root))

    path.write_text(
        original.replace(anchor, f"{anchor} artifacts/extra.json"),
        encoding="utf-8",
    )

    assert any("attest-build-provenance" in item for item in check(governed_root))


def test_unknown_maintainer_field_is_not_ignored(governed_root: Path) -> None:
    """Misspelled governance fields must fail rather than appear enforced."""
    path = governed_root / ".github/maintainers.json"
    value = json.loads(path.read_text(encoding="utf-8"))
    value["maintainer_profile"] = "unapproved"
    path.write_text(json.dumps(value), encoding="utf-8")

    assert any("fields" in item for item in check(governed_root))


def test_duplicate_workflow_keys_fail(governed_root: Path) -> None:
    """A later duplicate cannot override an earlier workflow permission declaration."""
    path = governed_root / ".github/workflows/toolkit-ci.yml"
    path.write_text(
        path.read_text(encoding="utf-8") + "\npermissions: write-all\n",
        encoding="utf-8",
    )

    assert any("duplicate" in item for item in check(governed_root))


def test_release_upload_uses_the_verified_flat_stage(governed_root: Path) -> None:
    """Switching back to multiple source paths would break checksum verification."""
    path = governed_root / ".github/workflows/toolkit-ci.yml"
    path.write_text(
        path.read_text(encoding="utf-8").replace(
            "path: build/release/*", "path: build/distributions/*"
        ),
        encoding="utf-8",
    )

    assert any("artifact" in item for item in check(governed_root))


@pytest.mark.parametrize(
    ("name", "old", "new"),
    [
        (
            "main.json",
            '"require_code_owner_review": false',
            '"require_code_owner_review": true',
        ),
        ("main.json", '"bypass_mode": "pull_request"', '"bypass_mode": "always"'),
        (
            "main.json",
            '"require_extra_approval_for_unattributed_changes": true',
            '"require_extra_approval_for_unattributed_changes": false',
        ),
        ("main.json", '"actor_id": 5', '"actor_id": 4'),
        ("main.json", '"actor_type": "RepositoryRole"', '"actor_type": "User"'),
        (
            "release-tags.json",
            '"bypass_actors": []',
            '"bypass_actors": [{"actor_id": 5}]',
        ),
        ("main-checks.json", '"Required toolkit checks"', '"verify"'),
        (
            "main.json",
            '"allowed_merge_methods": ["squash"]',
            '"allowed_merge_methods": ["merge", "squash"]',
        ),
        (
            "main-checks.json",
            '"alerts_threshold": "errors"',
            '"alerts_threshold": "none"',
        ),
        (
            "main-checks.json",
            '"security_alerts_threshold": "high_or_higher"',
            '"security_alerts_threshold": "critical"',
        ),
        ("main-checks.json", '{ "type": "required_linear_history" },', ""),
        ("main-checks.json", '"Conventional pull request title"', '"title"'),
        ("main-checks.json", '"Dependency changes"', '"Optional dependency review"'),
        ("main.json", '"review_on_push": true', '"review_on_push": false'),
        (
            "main.json",
            '"review_draft_pull_requests": false',
            '"review_draft_pull_requests": true',
        ),
        ("main.json", '"type": "copilot_code_review"', '"type": "removed_review"'),
        ("main-checks.json", '"type": "code_scanning"', '"type": "removed_scanning"'),
        (
            "main-checks.json",
            '"bypass_actors": []',
            '"bypass_actors": [{"actor_id": 5}]',
        ),
        ("release-tags.json", '{ "type": "update" }', '{ "type": "creation" }'),
        ("release-tags.json", ', "refs/tags/delivery-v*"', ""),
    ],
)
def test_weakened_ruleset_is_rejected(
    governed_root: Path, name: str, old: str, new: str
) -> None:
    """Importable repository rules cannot silently drop review or tag protection."""
    path = governed_root / ".github/rulesets" / name
    text = path.read_text(encoding="utf-8")
    assert old in text
    path.write_text(text.replace(old, new), encoding="utf-8")

    assert any(name in item for item in check(governed_root))


def test_unreviewed_workflow_file_is_rejected(governed_root: Path) -> None:
    """New workflows need a reviewed policy entry before they can run."""
    (governed_root / ".github/workflows/extra.yml").write_text(
        "name: extra\n", encoding="utf-8"
    )

    assert any("inventory" in item for item in check(governed_root))


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("types: [opened, edited, synchronize, reopened]", "types: [opened]"),
        ("types: [opened, edited, synchronize, reopened]", "types: [edited]"),
        ("  merge_group:\n", ""),
        (
            "  audit:\n    if: github.event_name == 'pull_request'\n",
            '  audit:\n    if: "false"\n',
        ),
        ("    needs: audit\n", ""),
        ("    needs: audit\n", '    needs: audit\n    if: "false"\n'),
        ("    needs: audit\n", "    needs: audit\n    if: always()\n"),
        (
            "    needs: audit\n",
            "    needs: audit\n    if: github.event_name == 'merge_group'\n",
        ),
        ("    needs: audit\n", "    needs: audit\n    continue-on-error: true\n"),
        ("  title:\n", "  title:\n    name: Conventional pull request title\n"),
        ("name: Conventional pull request title", "name: Title"),
        (
            "if: always() && github.event_name == 'pull_request'",
            "if: github.event_name == 'pull_request'",
        ),
        ("needs: [audit, title]", "needs: [title]"),
        ('test "$result" = success', "true"),
        (" --allowed-prefixes\n", "\n"),
        (
            'run: uv run --locked cz check --message "$PR_TITLE"',
            (
                "run: uv run --locked cz check --message "
                '"${{ github.event.pull_request.title }}"'
            ),
        ),
        (
            "        env:\n          # The untrusted",
            "        continue-on-error: true\n        env:\n          # The untrusted",
        ),
    ],
)
def test_weakened_pull_request_title_check_is_rejected(
    governed_root: Path, old: str, new: str
) -> None:
    """Retitled pull requests stay checked, audited, and safe from title injection."""
    path = governed_root / ".github/workflows/toolkit-pr-title.yml"
    text = path.read_text(encoding="utf-8")
    assert old in text
    path.write_text(text.replace(old, new), encoding="utf-8")

    assert any("toolkit-pr-title.yml" in item for item in check(governed_root))


def test_scorecard_cannot_gain_write_permissions(governed_root: Path) -> None:
    """The supply-chain posture job keeps only its reviewed token permissions."""
    path = governed_root / ".github/workflows/security-scorecard.yml"
    text = path.read_text(encoding="utf-8")
    path.write_text(
        text.replace("      actions: read", "      actions: write"), encoding="utf-8"
    )

    assert any("permissions" in item for item in check(governed_root))


def test_dependency_review_runs_only_on_pull_requests(
    governed_root: Path,
) -> None:
    """Dependency Review API checks require PR base/head commits."""
    path = governed_root / ".github/workflows/security-dependency-review.yml"
    text = path.read_text(encoding="utf-8")
    path.write_text(
        text.replace("  pull_request:\n", "  merge_group:\n  pull_request:\n")
    )

    assert any("dependency review" in item for item in check(governed_root))


@pytest.mark.parametrize(
    ("before", "after"),
    [
        ("name: Dependency changes", "name: Changes"),
        ("if: github.event.repository.visibility == 'public'", "if: false"),
        (
            "      - uses: actions/dependency-review-action@",
            "      - continue-on-error: true\n        uses: actions/dependency-review-action@",
        ),
    ],
)
def test_dependency_review_produces_the_required_check(
    governed_root: Path, before: str, after: str
) -> None:
    """A missing, skipped or advisory producer cannot protect a required status."""
    path = governed_root / ".github/workflows/security-dependency-review.yml"
    text = path.read_text(encoding="utf-8")
    assert before in text
    path.write_text(text.replace(before, after), encoding="utf-8")

    assert any("Dependency changes" in item for item in check(governed_root))


_REVIEW_SCOPES = "fail-on-scopes: runtime, development, unknown"


@pytest.mark.parametrize(
    ("version", "accepted"), [("0.39.4", True), ("0.35.1", False), ("0.40.0", False)]
)
def test_dependency_review_bounds_apm_exception(
    tmp_path: Path, version: str, accepted: bool
) -> None:
    """A package exception must not automatically approve the next APM release."""
    path = _SOURCE / ".github/workflows/security-dependency-review.yml"
    steps = yaml.safe_load(path.read_text(encoding="utf-8"))["jobs"]["review"]["steps"]
    guard = next(step["run"] for step in steps if step.get("id") == "apm")
    change = {
        "change_type": "added",
        "manifest": "uv.lock",
        "package_url": f"pkg:pypi/apm-cli@{version}",
        "license": "Apache-2.0 AND BSD-3-Clause AND LicenseRef-scancode-public-domain AND MIT AND Unlicense",
    }
    (tmp_path / "dependency-pages.json").write_text(json.dumps([[change]]))
    output = tmp_path / "output"
    output.touch()
    subprocess.run(  # noqa: S603 - fixed interpreter and repository-owned workflow step
        [sys.executable, "-c", guard],
        env={**os.environ, "RUNNER_TEMP": str(tmp_path), "GITHUB_OUTPUT": str(output)},
        check=True,
    )
    assert ("exception=pkg:pypi/apm-cli," in output.read_text()) is accepted


@pytest.mark.parametrize(
    "weakened",
    [
        f"fail-on-severity: high\n          {_REVIEW_SCOPES}",
        f"license-check: false\n          {_REVIEW_SCOPES}",
        f"vulnerability-check: false\n          {_REVIEW_SCOPES}",
        "fail-on-scopes: runtime",
    ],
)
def test_dependency_review_cannot_be_weakened(
    governed_root: Path, weakened: str
) -> None:
    """Omitted inputs keep the action's strict defaults; weaker explicit ones fail."""
    path = governed_root / ".github/workflows/security-dependency-review.yml"
    text = path.read_text(encoding="utf-8")
    assert _REVIEW_SCOPES in text
    path.write_text(text.replace(_REVIEW_SCOPES, weakened, 1), encoding="utf-8")

    assert any("every dependency scope" in item for item in check(governed_root))


def test_dependency_audit_precedes_installing_the_lock(governed_root: Path) -> None:
    """Swapping the audit after sync would install unaudited packages first."""
    path = governed_root / ".github/workflows/security-dependency-audit.yml"
    text = path.read_text(encoding="utf-8")
    audit = "uv run --no-project python scripts/audit_dependencies.py"
    sync = "uv sync --locked\n"
    assert audit in text
    assert sync in text
    swapped = text.replace(audit, "AUDIT").replace(sync, audit + "\n")
    path.write_text(swapped.replace("AUDIT", sync.strip()), encoding="utf-8")

    assert any("audited before" in item for item in check(governed_root))


@pytest.mark.parametrize("job", ["verify", "precommit", "smoke"])
@pytest.mark.parametrize(
    "dependency",
    [
        "",
        "    needs: coverage\n",
        "    needs: audit\n    if: always()\n",
        "    needs: [audit]\n    if: ${{ !cancelled() }}\n",
    ],
)
def test_ci_consumers_require_a_successful_audit(
    governed_root: Path, job: str, dependency: str
) -> None:
    """Every full install must wait for success, not just completion, of the audit."""
    path = governed_root / ".github/workflows/toolkit-ci.yml"
    text = path.read_text(encoding="utf-8")
    header = f"  {job}:\n"
    text = text.replace(header + "    needs: audit\n", header, 1)
    path.write_text(text.replace(header, header + dependency, 1), encoding="utf-8")

    assert any("audited before" in item for item in check(governed_root))


def test_ci_audit_dependencies_accept_list_syntax(governed_root: Path) -> None:
    """GitHub's string and list forms express the same reviewed dependency."""
    path = governed_root / ".github/workflows/toolkit-ci.yml"
    path.write_text(
        path.read_text(encoding="utf-8").replace(
            "    needs: audit\n", "    needs: [audit]\n"
        ),
        encoding="utf-8",
    )

    assert check(governed_root) == []


@pytest.mark.parametrize("name", ["main.json", "main-checks.json", "release-tags.json"])
@pytest.mark.parametrize("exclude", [None, ["~DEFAULT_BRANCH"], ["refs/tags/v*"]])
def test_ruleset_exclusions_require_review(
    governed_root: Path, name: str, exclude: list[str] | None
) -> None:
    """An include pattern is no protection if an exclusion can remove its refs."""
    path = governed_root / ".github/rulesets" / name
    value = json.loads(path.read_text(encoding="utf-8"))
    refs = value["conditions"]["ref_name"]
    if exclude is None:
        del refs["exclude"]
    else:
        refs["exclude"] = exclude
    path.write_text(json.dumps(value), encoding="utf-8")

    assert any("scope" in item for item in check(governed_root))


@pytest.mark.parametrize("count", [None, 0, -1, 2, True, "1"])
def test_ruleset_review_count_is_the_reviewed_positive_integer(
    governed_root: Path, count: object
) -> None:
    """Zero, booleans, coercions and unreviewed counts cannot change approval policy."""
    path = governed_root / ".github/rulesets/main.json"
    value = json.loads(path.read_text(encoding="utf-8"))
    review = next(rule for rule in value["rules"] if rule["type"] == "pull_request")
    if count is None:
        del review["parameters"]["required_approving_review_count"]
    else:
        review["parameters"]["required_approving_review_count"] = count
    path.write_text(json.dumps(value), encoding="utf-8")

    assert any("review count" in item for item in check(governed_root))


@pytest.mark.parametrize("strict", [None, True, 0, "false"])
def test_ruleset_status_checks_pin_the_reviewed_strictness(
    governed_root: Path, strict: object
) -> None:
    """Strictness is an explicit reviewed boolean, not a missing or truthy value."""
    path = governed_root / ".github/rulesets/main-checks.json"
    value = json.loads(path.read_text(encoding="utf-8"))
    status = next(
        rule for rule in value["rules"] if rule["type"] == "required_status_checks"
    )
    if strict is None:
        del status["parameters"]["strict_required_status_checks_policy"]
    else:
        status["parameters"]["strict_required_status_checks_policy"] = strict
    path.write_text(json.dumps(value), encoding="utf-8")

    assert any("strict" in item for item in check(governed_root))


@pytest.mark.parametrize("name", ["main.json", "main-checks.json", "release-tags.json"])
@pytest.mark.parametrize("change", ["duplicate", "unknown", "malformed"])
def test_ruleset_rule_inventory_is_closed_and_unique(
    governed_root: Path, name: str, change: str
) -> None:
    """A dictionary projection must not hide duplicate or unreviewed rule entries."""
    path = governed_root / ".github/rulesets" / name
    value = json.loads(path.read_text(encoding="utf-8"))
    added = {
        "duplicate": value["rules"][0],
        "unknown": {"type": "unreviewed"},
        "malformed": {"parameters": {}},
    }
    value["rules"].append(added[change])
    path.write_text(json.dumps(value), encoding="utf-8")

    assert any("rule inventory" in item for item in check(governed_root))


@pytest.mark.parametrize("ecosystem", ["bun", "docker"])
def test_dependabot_covers_every_configured_ecosystem(
    governed_root: Path, ecosystem: str
) -> None:
    """JavaScript tooling and the container image are not optional update surfaces."""
    path = governed_root / ".github/dependabot.yml"
    value = yaml.safe_load(path.read_text(encoding="utf-8"))
    value["updates"] = [
        item for item in value["updates"] if item["package-ecosystem"] != ecosystem
    ]
    path.write_text(yaml.safe_dump(value), encoding="utf-8")

    assert any(
        f"{ecosystem} updates are required" in item for item in check(governed_root)
    )


@pytest.mark.parametrize("ecosystem", ["bun", "docker"])
def test_dependabot_surface_labels_are_declared(
    governed_root: Path, ecosystem: str
) -> None:
    """Each newly covered ecosystem uses the same reviewed label inventory."""
    path = governed_root / ".github/dependabot.yml"
    value = yaml.safe_load(path.read_text(encoding="utf-8"))
    entry = next(
        item for item in value["updates"] if item["package-ecosystem"] == ecosystem
    )
    entry["labels"] = ["undeclared-surface-label"]
    path.write_text(yaml.safe_dump(value), encoding="utf-8")

    assert any("undeclared-surface-label" in item for item in check(governed_root))


@pytest.mark.parametrize("labels", [None, [], ["undeclared-capability-label"]])
def test_capability_change_form_requires_declared_labels(
    governed_root: Path, labels: list[str] | None
) -> None:
    """The capability intake form cannot escape the other forms' label contract."""
    path = governed_root / ".github/ISSUE_TEMPLATE/capability-change.yml"
    value = yaml.safe_load(path.read_text(encoding="utf-8"))
    if labels is None:
        del value["labels"]
    else:
        value["labels"] = labels
    path.write_text(yaml.safe_dump(value), encoding="utf-8")

    assert any("capability-change.yml" in item for item in check(governed_root))


@pytest.mark.parametrize(
    ("relative", "old", "new", "expected"),
    [
        (
            ".github/workflows/toolkit-ci.yml",
            "uses: $/.github/workflows/security-dependency-audit.yml",
            "uses: ./.github/workflows/security-dependency-audit.yml",
            "reusable",
        ),
        (
            ".github/workflows/toolkit-release.yml",
            "uses: $/.github/workflows/toolkit-ci.yml",
            "uses: ./.github/workflows/toolkit-ci.yml",
            "reusable",
        ),
        (
            ".github/workflows/security-dependency-audit.yml",
            "  workflow_call:\n",
            "",
            "reusable triggers",
        ),
        (
            ".github/dependabot.yml",
            "package-ecosystem: devcontainers",
            "package-ecosystem: docker",
            "devcontainers updates are required",
        ),
    ],
)
def test_dependency_audit_wiring_cannot_drift(
    governed_root: Path, relative: str, old: str, new: str, expected: str
) -> None:
    """Self-repository calls, scheduled audits, and update coverage stay required."""
    path = governed_root / relative
    text = path.read_text(encoding="utf-8")
    assert old in text
    path.write_text(text.replace(old, new), encoding="utf-8")

    assert any(expected in item for item in check(governed_root))


@pytest.mark.parametrize(
    ("relative", "old", "new", "expected"),
    [
        (
            ".github/ISSUE_TEMPLATE/config.yml",
            "blank_issues_enabled: false",
            "blank_issues_enabled: true",
            "blank issues",
        ),
        (
            ".github/ISSUE_TEMPLATE/config.yml",
            "/security/advisories/new",
            "/issues/new",
            "private security",
        ),
        (
            ".github/ISSUE_TEMPLATE/bug.yml",
            "labels: [bug]\n",
            "",
            "labels",
        ),
        (
            ".github/ISSUE_TEMPLATE/bug.yml",
            "labels: [bug]",
            "labels: [undefined-label]",
            "undefined-label",
        ),
        (
            ".github/release.yml",
            "labels: [documentation]",
            "labels: [not-in-inventory]",
            "not-in-inventory",
        ),
        (
            ".github/dependabot.yml",
            "labels: [dependencies, ci]",
            "labels: [dependencies, undeclared-bot-label]",
            "undeclared-bot-label",
        ),
        (
            ".github/dependabot.yml",
            "package-ecosystem: pre-commit",
            "package-ecosystem: npm",
            "pre-commit updates are required",
        ),
        (
            ".github/dependabot.yml",
            "version: 2",
            "version: 1",
            "version 2",
        ),
    ],
)
def test_issue_intake_and_release_labels_stay_consistent(
    governed_root: Path, relative: str, old: str, new: str, expected: str
) -> None:
    """Public intake cannot reopen blank issues or reference undefined labels."""
    path = governed_root / relative
    text = path.read_text(encoding="utf-8")
    assert old in text
    path.write_text(text.replace(old, new), encoding="utf-8")

    assert any(expected in item for item in check(governed_root))


def test_security_instructions_are_valid_reporting_fallback(
    governed_root: Path,
) -> None:
    """SECURITY.md is a valid fallback while GitHub private reporting is unavailable."""
    path = governed_root / ".github/ISSUE_TEMPLATE/config.yml"
    text = path.read_text(encoding="utf-8")
    path.write_text(
        text.replace(
            "/security/advisories/new",
            "/blob/main/SECURITY.md",
        ),
        encoding="utf-8",
    )

    assert check(governed_root) == []


def test_security_contact_link_must_match_the_approved_repository(
    governed_root: Path,
) -> None:
    """The private reporting link cannot point at a different repository."""
    config = governed_root / ".github/maintainers.json"
    value = json.loads(config.read_text(encoding="utf-8"))
    value["repository"] = "example-owner/other-repo"
    config.write_text(json.dumps(value), encoding="utf-8")

    assert any("repository" in item for item in check(governed_root))


@pytest.mark.parametrize(
    ("old", "new", "expected"),
    [
        ("          version: v11.3.1\n", "", "Codecov"),
        (
            "flags: python",
            "flags: python\n          skip_validation: true",
            "Codecov",
        ),
        (
            "flags: python",
            "flags: python\n          token: ${{ secrets.CODECOV_TOKEN }}",
            "Codecov",
        ),
        (
            "name: coverage-report\n          path: build/coverage/coverage.xml",
            "name: coverage-report\n          path: build/**",
            "artifact upload",
        ),
    ],
)
def test_codecov_upload_stays_pinned_validated_and_tokenless(
    governed_root: Path, old: str, new: str, expected: str
) -> None:
    """The coverage upload cannot download a floating CLI or store a token."""
    path = governed_root / ".github/workflows/toolkit-ci.yml"
    text = path.read_text(encoding="utf-8")
    assert old in text
    path.write_text(text.replace(old, new, 1), encoding="utf-8")

    assert any(expected in item for item in check(governed_root))


def test_oidc_permission_is_limited_to_the_upload_job(governed_root: Path) -> None:
    """Project code in the verification matrix never receives an OIDC token."""
    path = governed_root / ".github/workflows/toolkit-ci.yml"
    text = path.read_text(encoding="utf-8")
    marker = "    runs-on: ${{ matrix.os }}\n    timeout-minutes: 45\n"
    assert marker in text
    path.write_text(
        text.replace(
            marker,
            marker + "    permissions:\n      contents: read\n      id-token: write\n",
            1,
        ),
        encoding="utf-8",
    )

    assert any("unapproved permissions" in item for item in check(governed_root))


@pytest.mark.parametrize(
    ("old", "new"),
    [
        (
            "needs: [verify, precommit, smoke, audit, coverage]",
            "needs: [verify, precommit, smoke]",
        ),
        ("needs: [verify, precommit, smoke, audit, coverage]", "needs: verify"),
        ("    if: always()\n    needs:", "    needs:"),
    ],
)
def test_required_summary_must_aggregate_every_ci_job(
    governed_root: Path, old: str, new: str
) -> None:
    """A job left out of the required summary could fail without blocking merges."""
    path = governed_root / ".github/workflows/toolkit-ci.yml"
    text = path.read_text(encoding="utf-8")
    assert old in text
    path.write_text(text.replace(old, new, 1), encoding="utf-8")

    assert any("required summary" in item for item in check(governed_root))


def test_every_step_job_declares_a_timeout(governed_root: Path) -> None:
    """A hung job must not consume the six-hour default runner budget."""
    path = governed_root / ".github/workflows/toolkit-ci.yml"
    text = path.read_text(encoding="utf-8")
    marker = "    timeout-minutes: 30\n"
    assert marker in text
    path.write_text(text.replace(marker, "", 1), encoding="utf-8")

    assert any("explicit timeout" in item for item in check(governed_root))


@pytest.mark.parametrize(
    ("before", "after"),
    [
        ('workflows: ["Toolkit CI"]', 'workflows: ["Other workflow"]'),
        ("types: [completed]", "types: [requested]"),
        (
            "github.event.workflow_run.conclusion == 'success'",
            "github.event.workflow_run.conclusion == 'failure'",
        ),
        ("if: needs.inspect.outputs.eligible == 'true'", "if: always()"),
        ("TESTED_SHA: ${{ github.event.workflow_run.head_sha }}", "TESTED_SHA: latest"),
        (
            "PR_NUMBER: ${{ github.event.workflow_run.pull_requests[0].number }}",
            "PR_NUMBER: 1",
        ),
        (
            "pull-requests: write",
            "pull-requests: read",
        ),
        (
            '--match-head-commit "$TESTED_SHA"',
            "--admin",
        ),
        ('-f commit_id="$TESTED_SHA" ', ""),
        ("-f event=APPROVE", "-f event=COMMENT"),
        (" and .head.sha == env.TESTED_SHA", ""),
        ("&& steps.target.outputs.armed == 'false'", ""),
        ("github.event.workflow_run.actor.login == 'dependabot[bot]' &&\n", ""),
    ],
)
def test_dependabot_auto_merge_stays_after_verified_ci_and_scoped(
    governed_root: Path, before: str, after: str
) -> None:
    """Only verified Dependabot PRs may receive the narrowly-scoped write token."""
    path = governed_root / ".github/workflows/dependabot-auto-merge.yml"
    text = path.read_text(encoding="utf-8")
    assert before in text
    path.write_text(text.replace(before, after, 1), encoding="utf-8")

    assert any("dependabot-auto-merge.yml:" in item for item in check(governed_root))


def test_dependabot_auto_merge_must_not_checkout_or_run_pr_code(
    governed_root: Path,
) -> None:
    """Privileged follow-up runs cannot execute an untrusted pull request."""
    path = governed_root / ".github/workflows/dependabot-auto-merge.yml"
    text = path.read_text(encoding="utf-8")
    marker = "    steps:\n"
    assert marker in text
    path.write_text(
        text.replace(
            marker,
            marker
            + "      - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1\n",
            1,
        ),
        encoding="utf-8",
    )

    assert any("without checking out code" in item for item in check(governed_root))


def test_dependabot_trigger_requires_the_named_ci_producer(governed_root: Path) -> None:
    """Renaming the upstream workflow must not silently disable the follow-up."""
    path = governed_root / ".github/workflows/toolkit-ci.yml"
    text = path.read_text(encoding="utf-8")
    path.write_text(
        text.replace("name: Toolkit CI\n", "name: Build\n", 1), encoding="utf-8"
    )
    assert any(
        "Toolkit CI" in item and "toolkit-ci.yml" in item
        for item in check(governed_root)
    )


def test_dependabot_merge_cannot_ignore_a_changed_target(governed_root: Path) -> None:
    """The write job must not submit an unconditional request after the read job."""
    path = governed_root / ".github/workflows/dependabot-auto-merge.yml"
    text = path.read_text(encoding="utf-8")
    path.write_text(
        text.replace("        if: steps.target.outputs.eligible == 'true'\n", ""),
        encoding="utf-8",
    )
    assert any("dependabot-auto-merge.yml:" in item for item in check(governed_root))


@pytest.mark.parametrize(
    ("case", "eligible", "configuration_error"),
    [
        ("ready", True, False),
        ("human", False, False),
        ("fork", False, False),
        ("private", False, False),
        ("wrong-base", False, False),
        ("new-head", False, False),
        ("draft", False, False),
        # Re-approve after a rebase dismissed the approval of an armed PR.
        ("already-enabled", True, False),
        ("foreign-commit", False, False),
        ("no-commits", False, False),
        ("major", False, False),
        ("no-metadata", False, False),
        # pre-commit revisions and digest refreshes carry no update-type.
        ("unclassified", True, False),
        ("missing-review-rule", False, True),
        ("unbound-review-rule", False, True),
    ],
)
def test_dependabot_selection_against_live_metadata(
    tmp_path: Path, case: str, *, eligible: bool, configuration_error: bool
) -> None:
    """Run the workflow decision with synthetic API responses, not a second implementation."""
    path = _SOURCE / ".github/workflows/dependabot-auto-merge.yml"
    steps = yaml.safe_load(path.read_text(encoding="utf-8"))["jobs"]["inspect"]["steps"]
    script = next(step["run"] for step in steps if step.get("id") == "select")
    repository = "example/kit"
    sha = "a" * 40
    pull = {
        "state": "open",
        "draft": case == "draft",
        "auto_merge": {} if case == "already-enabled" else None,
        "user": {"login": "maintainer" if case == "human" else "dependabot[bot]"},
        "head": {
            "repo": {"full_name": "other/kit" if case == "fork" else repository},
            "ref": "dependabot/uv/package",
            "sha": "new" if case == "new-head" else sha,
        },
        "base": {
            "repo": {
                "full_name": repository,
                "visibility": "private" if case == "private" else "public",
            },
            "ref": "dev" if case == "wrong-base" else "main",
        },
    }
    checks = [
        {
            "context": "Dependency changes",
            "integration_id": None if case == "unbound-review-rule" else 15368,
        }
    ]
    rules = {
        "type": "required_status_checks",
        "parameters": {"required_status_checks": checks},
    }
    authors = {
        "foreign-commit": ["dependabot[bot]", "maintainer"],
        "no-commits": [],
    }.get(case, ["dependabot[bot]"])
    update = {
        "major": "  update-type: version-update:semver-major\n",
        "unclassified": "",
    }.get(case, "  update-type: version-update:semver-minor\n")
    message = (
        "build(deps): Bump package\n\n---\nupdated-dependencies:\n"
        f"- dependency-name: package\n{update}...\n"
    )
    commits = [
        {
            "author": {"login": login},
            "commit": {"message": "build: bump" if case == "no-metadata" else message},
        }
        for login in authors
    ]
    (tmp_path / "pr.json").write_text(json.dumps(pull), encoding="utf-8")
    (tmp_path / "commits.json").write_text(json.dumps([commits]), encoding="utf-8")
    (tmp_path / "rules.json").write_text(
        json.dumps([[], [] if case == "missing-review-rule" else [rules]]),
        encoding="utf-8",
    )
    output = tmp_path / "github-output"
    output.touch()
    result = subprocess.run(  # noqa: S603 - fixed interpreter and checked-in decision step
        [sys.executable, "-I", "-c", script],
        env={
            **{key: os.environ[key] for key in ("SYSTEMROOT",) if key in os.environ},
            "GITHUB_REPOSITORY": repository,
            "TESTED_SHA": sha,
            "GITHUB_OUTPUT": str(output),
            "RUNNER_TEMP": str(tmp_path),
        },
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == int(configuration_error), result.stderr
    if configuration_error:
        assert "Require the GitHub Actions 'Dependency changes' status" in result.stderr
    assert output.read_text(encoding="utf-8").splitlines() == (
        ["eligible=true"] if eligible else []
    )
