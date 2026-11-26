# /// script
# requires-python = ">=3.13"
# dependencies = []
# ///
"""Stdlib preflight for an explicitly bounded Activity policy; no SDK simulation."""

import argparse
from dataclasses import dataclass
from datetime import timedelta
import sys

_ZERO = timedelta(0)
_SELF_TEST_STEP = timedelta(seconds=1)
_SELF_TEST_ATTEMPT = timedelta(seconds=10)
_SELF_TEST_BUDGET = timedelta(minutes=1)
_SELF_TEST_ATTEMPTS = 3


class InvalidPolicyError(ValueError):
    """The configured Activity timeouts or retry bounds are incoherent."""


@dataclass(frozen=True, kw_only=True, slots=True)
class ActivityPolicy:
    """Validate durations and attempt count before constructing SDK options.

    Attributes:
        start_to_close (timedelta): Positive duration for one attempt.
        schedule_to_close (timedelta): Overall queue, execution and retry budget.
        heartbeat (timedelta | None): Optional positive heartbeat timeout below the
            attempt timeout; set it for long-running or resumable Activities.
        retry_initial (timedelta): Positive initial retry delay.
        retry_maximum (timedelta): Maximum retry delay, at least the initial delay.
        maximum_attempts (int): Positive finite total attempts, including the first.
    """

    start_to_close: timedelta
    schedule_to_close: timedelta
    retry_initial: timedelta
    retry_maximum: timedelta
    maximum_attempts: int
    heartbeat: timedelta | None = None

    def __post_init__(self) -> None:
        """Reject invalid budgets.

        Raises:
            InvalidPolicyError: A duration or retry bound is incoherent.
        """
        durations = (
            self.start_to_close,
            self.schedule_to_close,
            self.retry_initial,
            self.retry_maximum,
        )
        if min(durations) <= _ZERO or self.maximum_attempts <= 0:
            message = "durations and maximum_attempts must be positive"
            raise InvalidPolicyError(message)
        if not self.start_to_close <= self.schedule_to_close:
            message = "require start_to_close <= schedule_to_close"
            raise InvalidPolicyError(message)
        if self.heartbeat is not None and not (
            _ZERO < self.heartbeat < self.start_to_close
        ):
            message = "require 0 < heartbeat < start_to_close when heartbeat is set"
            raise InvalidPolicyError(message)
        if not self.retry_initial <= self.retry_maximum <= self.schedule_to_close:
            message = "require retry_initial <= retry_maximum <= schedule_to_close"
            raise InvalidPolicyError(message)


def _synthetic_policy(heartbeat: timedelta) -> ActivityPolicy:
    """Build a synthetic policy around ``heartbeat`` with otherwise valid bounds."""
    return ActivityPolicy(
        start_to_close=_SELF_TEST_ATTEMPT,
        schedule_to_close=_SELF_TEST_BUDGET,
        heartbeat=heartbeat,
        retry_initial=_SELF_TEST_STEP,
        retry_maximum=_SELF_TEST_ATTEMPT,
        maximum_attempts=_SELF_TEST_ATTEMPTS,
    )


def self_test() -> list[str]:
    """Return a failure when a heartbeat beyond the attempt timeout is accepted.

    A rejected bounded policy propagates ``InvalidPolicyError``.
    """
    _synthetic_policy(_SELF_TEST_STEP)
    try:
        _synthetic_policy(_SELF_TEST_BUDGET)
    except InvalidPolicyError:
        return []
    return ["a heartbeat beyond the attempt timeout must be rejected"]


def main(argv: list[str] | None = None) -> int:
    """Run the synthetic ``--self-test``; import ``ActivityPolicy`` for settings."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--self-test", action="store_true", help="run synthetic regressions"
    )
    args = parser.parse_args(argv)
    if not args.self_test:
        parser.error("pass --self-test; import ActivityPolicy to check real settings")
    failures = self_test()
    sys.stderr.writelines(f"{failure}\n" for failure in failures)
    verdict = "failed" if failures else "passed"
    sys.stdout.write(f"Activity policy self-test {verdict}.\n")
    return int(bool(failures))


if __name__ == "__main__":
    raise SystemExit(main())
