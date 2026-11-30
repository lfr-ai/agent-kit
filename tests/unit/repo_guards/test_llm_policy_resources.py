"""Execute the shipped chat policy tests without an SDK or network."""

from collections.abc import Mapping
from pathlib import Path
import runpy
import sys
from types import FunctionType, ModuleType

import pytest

_ASSETS = (
    Path(__file__).resolve().parents[3]
    / "packages"
    / "ai"
    / ".apm"
    / "skills"
    / "kit-llm-client"
    / "assets"
)
_CASES = (
    "test_backoff_is_capped_exponential_with_full_jitter",
    "test_transient_errors_are_retried_then_succeed",
    "test_permanent_errors_are_not_retried",
    "test_retries_stop_at_max_attempts",
    "test_retry_after_is_honored_and_bounded",
    "test_attempt_timeout_shrinks_to_the_remaining_deadline",
    "test_retry_that_would_cross_the_deadline_is_not_attempted",
    "test_budget_rejects_oversized_requests_before_any_call",
    "test_budget_accounts_cost_from_the_price_table_and_stops_spending",
    "test_circuit_opens_after_threshold_and_probes_after_cool_down",
    "test_only_one_probe_runs_and_stale_success_does_not_close_circuit",
    "test_cancelled_probe_reopens_until_next_cool_down",
    "test_probe_failure_reopens_and_stale_failures_are_ignored",
    "test_permanent_probe_error_closes_circuit_without_retrying",
    "test_unexpected_probe_error_reopens_circuit",
    "test_concurrency_limit_is_enforced",
)
_REGRESSION_CASES = (
    "test_virtual_clock_drives_real_asyncio_deadlines",
    "test_overall_deadline_cancels_blocked_provider_and_releases_capacity",
    "test_overall_deadline_expires_while_capacity_is_still_occupied",
    "test_external_cancellation_of_provider_propagates_and_releases_capacity",
    "test_external_cancellation_of_capacity_wait_does_not_cancel_holder",
    "test_positive_finite_timeouts_allow_completion_at_minimum_capacity",
)
_INVALID_TIMEOUTS = [
    pytest.param(float("nan"), id="nan"),
    pytest.param(float("inf"), id="positive-infinity"),
    pytest.param(float("-inf"), id="negative-infinity"),
    pytest.param(0.0, id="zero"),
    pytest.param(-1.0, id="negative"),
]


@pytest.fixture
def policy_cases(monkeypatch: pytest.MonkeyPatch) -> Mapping[str, object]:
    for name in ("chat", "chat.application"):
        package = ModuleType(name)
        vars(package)["__path__"] = []
        monkeypatch.setitem(sys.modules, name, package)
    for name, filename in (
        ("chat.core", "core.py.template"),
        ("chat.testing", "fake_chat.py.template"),
        ("chat.application.policies", "policies.py.template"),
    ):
        module = ModuleType(name)
        monkeypatch.setitem(sys.modules, name, module)
        vars(module).update(runpy.run_path(str(_ASSETS / filename), run_name=name))
    return runpy.run_path(str(_ASSETS / "test_policies.py.template"))


def _case(cases: Mapping[str, object], name: str) -> FunctionType:
    example = cases[name]
    assert isinstance(example, FunctionType), f"{name} must be an executable test"
    return example


@pytest.mark.parametrize("case", _CASES)
def test_copied_policy_behavior(case: str, policy_cases: Mapping[str, object]) -> None:
    _case(policy_cases, case)()


def test_copied_policy_logs(
    policy_cases: Mapping[str, object], caplog: pytest.LogCaptureFixture
) -> None:
    _case(policy_cases, "test_logs_contain_metadata_but_never_content")(caplog)


@pytest.mark.parametrize(
    "kwargs",
    [
        {"max_attempts": 0},
        {"base_delay_s": -1.0},
        {"base_delay_s": 5.0, "max_delay_s": 1.0},
    ],
    ids=["no-attempts", "negative-delay", "inverted-delays"],
)
def test_copied_invalid_retry_settings(
    policy_cases: Mapping[str, object], kwargs: dict[str, float]
) -> None:
    _case(policy_cases, "test_invalid_retry_settings_are_rejected")(kwargs)


@pytest.mark.parametrize("case", _REGRESSION_CASES)
def test_deadline_and_cancellation_regression(
    case: str, policy_cases: Mapping[str, object]
) -> None:
    _case(policy_cases, case)()


@pytest.mark.parametrize("timeout_s", _INVALID_TIMEOUTS)
def test_request_timeout_validation(
    policy_cases: Mapping[str, object], timeout_s: float
) -> None:
    _case(policy_cases, "test_request_timeout_rejects_nonfinite_or_nonpositive_values")(
        timeout_s
    )


@pytest.mark.parametrize("timeout_s", _INVALID_TIMEOUTS)
def test_overall_deadline_validation(
    policy_cases: Mapping[str, object], timeout_s: float
) -> None:
    _case(
        policy_cases, "test_overall_deadline_rejects_nonfinite_or_nonpositive_values"
    )(timeout_s)


@pytest.mark.parametrize("max_concurrency", [0, -1], ids=["zero", "negative"])
def test_concurrency_validation(
    policy_cases: Mapping[str, object], max_concurrency: int
) -> None:
    _case(policy_cases, "test_nonpositive_concurrency_is_rejected_before_dispatch")(
        max_concurrency
    )
