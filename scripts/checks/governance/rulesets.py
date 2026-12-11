"""Importable rulesets for the default branch and release tags.

GitHub never counts an author's approval of their own pull request, so a sole
maintainer splits ``main`` in two: ``main.json`` requires one approval after the
last push and lets the admin role bypass it by pull request, while
``main-checks.json`` holds checks and history rules that nobody bypasses.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, TypedDict

from agent_kit.core.guards import is_int, is_json_object
from agent_kit.infrastructure.documents import load_json
from scripts.checks.governance.ci import PR_TITLE_CHECK, REVIEW_CHECK
from scripts.checks.governance.inputs import child_value

if TYPE_CHECKING:
    from pathlib import Path


class _RulesetContract(TypedDict):
    """Fixed target, scope, and protection rules of one importable ruleset."""

    target: str
    include: list[str]
    required: frozenset[str]


_RULESET_RULES = {
    "main.json": _RulesetContract(
        target="branch",
        include=["~DEFAULT_BRANCH"],
        required=frozenset({"copilot_code_review", "pull_request"}),
    ),
    "main-checks.json": _RulesetContract(
        target="branch",
        include=["~DEFAULT_BRANCH"],
        required=frozenset(
            {
                "code_scanning",
                "deletion",
                "non_fast_forward",
                "required_linear_history",
                "required_status_checks",
            }
        ),
    ),
    "release-tags.json": _RulesetContract(
        target="tag",
        include=["refs/tags/v*", "refs/tags/delivery-v*"],
        required=frozenset({"deletion", "non_fast_forward", "update"}),
    ),
}
_REQUIRED_CHECKS = [
    {"context": "Required toolkit checks"},
    {"context": PR_TITLE_CHECK},
    {"context": REVIEW_CHECK, "integration_id": 15368},
]
_REQUIRED_APPROVALS = 1
# Squash-only merges keep one Conventional Commit per pull request on main.
_MERGE_METHODS = ["squash"]
_CODE_SCANNING_TOOLS = [
    {
        "tool": "CodeQL",
        "alerts_threshold": "errors",
        "security_alerts_threshold": "high_or_higher",
    }
]
_COPILOT_REVIEW = {"review_draft_pull_requests": False, "review_on_push": True}
# The admin bypass merges the sole maintainer's own pull requests without approval.
# It covers only the review ruleset, never checks, and never direct pushes.
_ADMIN_ROLE_ID = 5
_BYPASS_ACTORS = {
    "main.json": [
        {
            "actor_id": _ADMIN_ROLE_ID,
            "actor_type": "RepositoryRole",
            "bypass_mode": "pull_request",
        }
    ],
    "main-checks.json": [],
    "release-tags.json": [],
}
_PULL_REQUEST_GUARDS = (
    "dismiss_stale_reviews_on_push",
    "require_last_push_approval",
    "required_review_thread_resolution",
    "require_extra_approval_for_unattributed_changes",
)
# The Dependabot workflow approves as github-actions[bot], never a code owner;
# requiring code-owner review would stall every dependency update.
_CODE_OWNER_REVIEW = False


def _ruleset(root: Path, name: str) -> list[str]:
    """Validate an importable repository ruleset without claiming it is applied.

    Args:
        root (Path): Repository root that holds ``.github/rulesets``.
        name (str): Ruleset file name, a key of the reviewed contracts.

    Returns:
        list[str]: Scope, inventory, and parameter findings; empty when it passes.
    """
    expected = _RULESET_RULES[name]
    try:
        raw = load_json((root / ".github/rulesets" / name).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return [f"rulesets/{name}: missing, invalid, or duplicate-key JSON"]
    if not is_json_object(raw):
        return [f"rulesets/{name}: ruleset must be a mapping"]
    findings = _ruleset_scope_findings(name, raw, expected)
    rules = raw.get("rules")
    entries = rules if isinstance(rules, list) else []
    typed: dict[str, object] = {
        kind: rule
        for rule in entries
        if is_json_object(rule) and isinstance(kind := rule.get("type"), str)
    }
    if len(typed) != len(entries) or set(typed) != expected["required"]:
        findings.append(
            f"rulesets/{name}: rule inventory must contain each reviewed type exactly once"
        )
    if name == "main.json":
        findings.extend(_main_review_parameters(typed))
    elif name == "main-checks.json":
        findings.extend(_main_check_parameters(typed))
    return findings


def _ruleset_scope_findings(
    name: str, raw: dict[str, object], expected: _RulesetContract
) -> list[str]:
    """Require the fixed target, scope, enforcement, and reviewed bypass actors.

    Args:
        name (str): Ruleset file name used to prefix each finding.
        raw (dict[str, object]): Decoded ruleset document.
        expected (_RulesetContract): Reviewed target, include refs, and required rule types.

    Returns:
        list[str]: Scope and bypass findings; empty when both match the contract.
    """
    findings: list[str] = []
    ref_name = child_value(raw.get("conditions"), "ref_name")
    if (
        raw.get("target") != expected["target"]
        or raw.get("enforcement") != "active"
        or not is_json_object(ref_name)
        or ref_name.get("include") != expected["include"]
        or ref_name.get("exclude") != []
    ):
        findings.append(f"rulesets/{name}: target, scope, and enforcement are fixed")
    if raw.get("bypass_actors") != _BYPASS_ACTORS[name]:
        findings.append(f"rulesets/{name}: bypass actors require explicit review")
    return findings


def _review_parameter_findings(parameters: object) -> list[str]:
    """Require the reviewed positive approval count and all review guards."""
    if not is_json_object(parameters):
        return ["rulesets/main.json: review parameters are required"]
    findings: list[str] = []
    if not all(parameters.get(guard) is True for guard in _PULL_REQUEST_GUARDS):
        findings.append("rulesets/main.json: review guards must all be enabled")
    if parameters.get("require_code_owner_review") is not _CODE_OWNER_REVIEW:
        findings.append(
            "rulesets/main.json: code-owner review would block Dependabot approval"
        )
    count = parameters.get("required_approving_review_count")
    if not is_int(count) or count != _REQUIRED_APPROVALS:
        findings.append(
            "rulesets/main.json: review count must remain the reviewed positive integer"
        )
    if parameters.get("allowed_merge_methods") != _MERGE_METHODS:
        findings.append("rulesets/main.json: pull requests merge by squash only")
    return findings


def _main_review_parameters(rules: dict[str, object]) -> list[str]:
    """Check review parameters of the default-branch review ruleset."""
    findings = _review_parameter_findings(
        child_value(rules.get("pull_request"), "parameters")
    )
    if child_value(rules.get("copilot_code_review"), "parameters") != _COPILOT_REVIEW:
        findings.append(
            "rulesets/main.json: Copilot reviews every push to a ready pull request"
        )
    return findings


def _main_check_parameters(rules: dict[str, object]) -> list[str]:
    """Check status-check and code-scanning parameters of the no-bypass ruleset."""
    findings: list[str] = []
    status_parameters = child_value(rules.get("required_status_checks"), "parameters")
    checks = child_value(status_parameters, "required_status_checks")
    if checks != _REQUIRED_CHECKS:
        findings.append(
            "rulesets/main-checks.json: require CI, PR title and the GitHub Actions dependency review"
        )
    if (
        not is_json_object(status_parameters)
        or status_parameters.get("strict_required_status_checks_policy") is not False
    ):
        # Strict mode re-runs CI after every merge; push CI on main catches skew instead.
        findings.append(
            "rulesets/main-checks.json: required status checks must set strict to false"
        )
    scanning = child_value(rules.get("code_scanning"), "parameters")
    if child_value(scanning, "code_scanning_tools") != _CODE_SCANNING_TOOLS:
        findings.append(
            "rulesets/main-checks.json: CodeQL must block errors and high security alerts"
        )
    return findings


def ruleset_findings(root: Path) -> list[str]:
    """Validate every reviewed ruleset under ``root`` without claiming it is applied."""
    return [finding for name in _RULESET_RULES for finding in _ruleset(root, name)]
