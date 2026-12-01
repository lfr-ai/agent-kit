"""Verification, dependency-audit, and dependency-review workflow contracts."""

from typing import Final

from agent_kit.core.guards import is_json_object
from scripts.checks.governance.actions import PYTHON_CHECK_REFERENCE
from scripts.checks.governance.inputs import (
    child_list,
    child_value,
    job_needs,
    run_commands,
)

CI_WORKFLOW: Final[str] = "toolkit-ci.yml"
PR_TITLE_WORKFLOW: Final[str] = "toolkit-pr-title.yml"
# Job name the main ruleset requires; squash merges commit the pull request title.
PR_TITLE_CHECK: Final[str] = "Conventional pull request title"
AUDIT_WORKFLOW: Final[str] = "security-dependency-audit.yml"
REVIEW_WORKFLOW: Final[str] = "security-dependency-review.yml"
REVIEW_CHECK: Final[str] = "Dependency changes"
AUDIT_CALL: Final[str] = f"$/.github/workflows/{AUDIT_WORKFLOW}"

_AUDIT_COMMAND = "uv run --no-project python scripts/audit_dependencies.py"
_SYNC_COMMAND = "uv sync --locked"
_REVIEW_SCOPES = {"runtime", "development", "unknown"}
# dependency-review-action v5 defaults to these strict values, so the workflow may
# omit them; an explicit value must still match.
_REVIEW_STRICT_DEFAULTS = {
    "fail-on-severity": "low",
    "license-check": "true",
    "vulnerability-check": "true",
}
_TITLE_COMMAND = 'uv run --locked cz check --message "$PR_TITLE" --allowed-prefixes'
_TITLE_ENV = {"PR_TITLE": "${{ github.event.pull_request.title }}"}
_TITLE_TYPES = {"opened", "edited", "synchronize", "reopened"}
_PULL_REQUEST_ONLY = "github.event_name == 'pull_request'"
_SUCCESS_ONLY = (None, "success()")
_TITLE_SUMMARY_STEP = {
    "name": "Require the audit and title check to pass",
    "env": {"RESULTS": "${{ join(needs.*.result, ' ') }}"},
    "run": 'for result in $RESULTS; do\n  test "$result" = success\ndone\n',
}


def _ci_audit_consumers(jobs: dict[str, object]) -> list[str]:
    """Keep full-install jobs behind a successful audit with no failure override."""
    findings: list[str] = []
    for identifier in ("verify", "precommit", "smoke"):
        job = jobs.get(identifier)
        needed = job_needs(job)
        if (
            not is_json_object(job)
            or needed is None
            or "audit" not in needed
            or job.get("if") not in (None, "success()")
        ):
            findings.append(
                f"{CI_WORKFLOW}: {identifier} dependencies must be audited before installation; "
                "need audit with success-only execution"
            )
    return findings


def _ci_python_check(jobs: dict[str, object]) -> list[str]:
    """Keep toolkit verification on the reviewed delivery gate without bypasses."""
    calls = [
        step
        for step in child_list(jobs.get("verify"), "steps")
        if is_json_object(step) and step.get("uses") == PYTHON_CHECK_REFERENCE
    ]
    if len(calls) != 1:
        return [f"{CI_WORKFLOW}: verify must invoke the source-bound Python check once"]
    step = calls[0]
    if (
        step.get("if") not in (None, "success()")
        or "continue-on-error" in step
        or child_value(step.get("with"), "task") not in (None, "verify")
    ):
        return [
            f"{CI_WORKFLOW}: the delivery verification gate must not be skipped or replaced"
        ]
    return []


def ci_findings(triggers: dict[str, object], jobs: dict[str, object]) -> list[str]:
    """Require gate triggers, a complete summary, and audit-before-install edges.

    Args:
        triggers (dict[str, object]): Decoded ``on`` mapping of the CI workflow.
        jobs (dict[str, object]): Decoded ``jobs`` mapping of the CI workflow.

    Returns:
        list[str]: One message per violated CI rule; empty when the workflow passes.
    """
    findings: list[str] = []
    if not {"pull_request", "merge_group", "workflow_call"}.issubset(triggers):
        findings.append(
            f"{CI_WORKFLOW}: PR, merge queue, and reusable verification triggers are required"
        )
    summary = jobs.get("checks")
    needed = job_needs(summary)
    if (
        not is_json_object(summary)
        or needed is None
        or sorted(str(item) for item in needed) != sorted(set(jobs) - {"checks"})
        or summary.get("if") != "always()"
    ):
        findings.append(
            f"{CI_WORKFLOW}: the required summary must always run and need every other job"
        )
    audit = jobs.get("audit")
    if not is_json_object(audit) or audit.get("uses") != AUDIT_CALL:
        findings.append(f"{CI_WORKFLOW}: the dependency audit must be a required job")
    findings.extend(_ci_audit_consumers(jobs))
    findings.extend(_ci_python_check(jobs))
    return findings


def _title_job(jobs: dict[str, object]) -> list[str]:
    """Check the title only after a successful audit, from env, without bypasses."""
    audit, title = jobs.get("audit"), jobs.get("title")
    steps = [
        step
        for step in child_list(title, "steps")
        if is_json_object(step) and step.get("run") == _TITLE_COMMAND
    ]
    if (
        child_value(audit, "uses") != AUDIT_CALL
        or child_value(audit, "if") != _PULL_REQUEST_ONLY
        or job_needs(title) != ["audit"]
        or child_value(title, "if") not in _SUCCESS_ONLY
        or child_value(title, "continue-on-error") is not None
        or len(steps) != 1
        or steps[0].get("env") != _TITLE_ENV
        or "if" in steps[0]
        or "continue-on-error" in steps[0]
    ):
        return [
            f"{PR_TITLE_WORKFLOW}: the audited title job must strictly check the title from env"
        ]
    return []


def _title_summary(jobs: dict[str, object]) -> list[str]:
    """Fail the one required title status when the audit or title job does not pass."""
    summary = jobs.get("checks")
    named = [
        key for key, job in jobs.items() if child_value(job, "name") == PR_TITLE_CHECK
    ]
    needed = job_needs(summary) or []
    if (
        named != ["checks"]
        or child_value(summary, "if") != f"always() && {_PULL_REQUEST_ONLY}"
        or sorted(str(item) for item in needed) != sorted(set(jobs) - {"checks"})
        or child_value(summary, "continue-on-error") is not None
        or child_list(summary, "steps") != [_TITLE_SUMMARY_STEP]
    ):
        return [
            f"{PR_TITLE_WORKFLOW}: the required title summary must fail unless every job passed"
        ]
    return []


def pr_title_findings(
    triggers: dict[str, object], jobs: dict[str, object]
) -> list[str]:
    """Re-check retitled pull requests after an audit and report in merge queues.

    Args:
        triggers (dict[str, object]): Decoded ``on`` mapping of the title workflow.
        jobs (dict[str, object]): Decoded ``jobs`` mapping of the title workflow.

    Returns:
        list[str]: One message per violated title rule; empty when the workflow passes.
    """
    findings: list[str] = []
    types = {str(item) for item in child_list(triggers.get("pull_request"), "types")}
    if not _TITLE_TYPES.issubset(types) or "merge_group" not in triggers:
        findings.append(
            f"{PR_TITLE_WORKFLOW}: new, edited, updated and reopened pull requests "
            "and merge queues must trigger it"
        )
    findings.extend(_title_job(jobs))
    findings.extend(_title_summary(jobs))
    return findings


def dependency_audit(triggers: dict[str, object], jobs: dict[str, object]) -> list[str]:
    """Require scheduled, reusable auditing that precedes installing the lock.

    Args:
        triggers (dict[str, object]): Decoded ``on`` mapping of the workflow.
        jobs (dict[str, object]): Decoded ``jobs`` mapping of the workflow.

    Returns:
        list[str]: Trigger and ordering findings; empty when the workflow passes.
    """
    findings: list[str] = []
    if not {"schedule", "workflow_call"}.issubset(triggers):
        findings.append(
            f"{AUDIT_WORKFLOW}: scheduled and reusable triggers are required"
        )
    commands = run_commands(jobs.get("audit"))
    if (
        _AUDIT_COMMAND not in commands
        or _SYNC_COMMAND not in commands
        or commands.index(_AUDIT_COMMAND) > commands.index(_SYNC_COMMAND)
    ):
        findings.append(
            f"{AUDIT_WORKFLOW}: the lock must be audited before it is installed"
        )
    return findings


def _dependency_review(jobs: dict[str, object]) -> list[str]:
    """Require vulnerability and license review for every dependency scope."""
    job = jobs.get("review")
    review = next(
        (
            step
            for step in child_list(job, "steps")
            if is_json_object(step)
            and str(step.get("uses", "")).startswith(
                "actions/dependency-review-action@"
            )
        ),
        None,
    )
    findings: list[str] = []
    job_conditions = (*_SUCCESS_ONLY, "github.event.repository.visibility == 'public'")
    if (
        child_value(job, "if") not in job_conditions
        or child_value(review, "if") not in _SUCCESS_ONLY
        or child_value(job, "continue-on-error") is not None
        or child_value(review, "continue-on-error") is not None
    ):
        findings.append(
            f"{REVIEW_WORKFLOW}: {REVIEW_CHECK} must block on review failure"
        )
    options = child_value(review, "with")
    scopes = (
        {scope.strip() for scope in str(options.get("fail-on-scopes", "")).split(",")}
        if is_json_object(options)
        else set()
    )
    if (
        not is_json_object(options)
        or any(
            str(options.get(name, default)) != default
            for name, default in _REVIEW_STRICT_DEFAULTS.items()
        )
        or not str(options.get("allow-licenses", "")).strip()
        or scopes != _REVIEW_SCOPES
    ):
        findings.append(
            f"{REVIEW_WORKFLOW}: vulnerability and license review must cover every dependency scope"
        )
    return findings


def dependency_review_workflow(
    triggers: dict[str, object], jobs: dict[str, object]
) -> list[str]:
    """Require complete dependency review limited to pull requests.

    Args:
        triggers (dict[str, object]): Decoded ``on`` mapping of the workflow.
        jobs (dict[str, object]): Decoded ``jobs`` mapping of the workflow.

    Returns:
        list[str]: Review-scope and trigger findings; empty when the workflow passes.
    """
    findings = _dependency_review(jobs)
    if triggers != {"pull_request": {"branches": ["main"]}}:
        findings.append(
            f"{REVIEW_WORKFLOW}: dependency review is supported only for pull_request events"
        )
    if child_value(jobs.get("review"), "name") != REVIEW_CHECK:
        findings.append(f"{REVIEW_WORKFLOW}: required job must be named {REVIEW_CHECK}")
    return findings
