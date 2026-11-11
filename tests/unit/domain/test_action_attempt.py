from datetime import UTC, datetime, timedelta
from uuid import UUID

import pytest

from dispytchr.domain.errors import InvalidAction
from dispytchr.domain.model.action_attempt import ActionAttempt, AttemptOutcome
from dispytchr.domain.model.identifiers import RequestId
from dispytchr.domain.model.timestamp import Timestamp

REQUEST = RequestId(UUID(int=1))
SENT_AT = Timestamp(datetime(2026, 11, 10, 12, 0, tzinfo=UTC))
ONE_HOUR = timedelta(hours=1)


def later(delta: timedelta) -> Timestamp:
    return Timestamp(SENT_AT.value + delta)


def test_named_constructors_set_the_outcome() -> None:
    assert ActionAttempt.succeeded(REQUEST, "send-welcome", SENT_AT).outcome is (
        AttemptOutcome.SUCCEEDED
    )
    assert ActionAttempt.skipped(REQUEST, "send-welcome", SENT_AT).outcome is AttemptOutcome.SKIPPED
    failed = ActionAttempt.failed(REQUEST, "send-welcome", SENT_AT, "smtp timeout")
    assert (failed.outcome, failed.error_summary) == (AttemptOutcome.FAILED, "smtp timeout")


def test_failed_attempt_needs_an_error_summary() -> None:
    with pytest.raises(InvalidAction):
        ActionAttempt(REQUEST, "send-welcome", SENT_AT, AttemptOutcome.FAILED)


@pytest.mark.parametrize("outcome", [AttemptOutcome.SUCCEEDED, AttemptOutcome.SKIPPED])
def test_only_a_failed_attempt_has_an_error_summary(outcome: AttemptOutcome) -> None:
    with pytest.raises(InvalidAction):
        ActionAttempt(REQUEST, "send-welcome", SENT_AT, outcome, "boom")


@pytest.mark.parametrize(
    ("elapsed", "within"),
    [
        pytest.param(timedelta(0), True, id="same-moment"),
        pytest.param(timedelta(minutes=10), True, id="10-minutes-later"),
        pytest.param(ONE_HOUR - timedelta(microseconds=1), True, id="just-before-the-end"),
        pytest.param(ONE_HOUR, False, id="exactly-at-the-end"),
        pytest.param(timedelta(hours=2), False, id="2-hours-later"),
    ],
)
def test_success_starts_the_cooldown(elapsed: timedelta, within: bool) -> None:
    attempt = ActionAttempt.succeeded(REQUEST, "send-welcome", SENT_AT)

    assert attempt.is_within_cooldown(ONE_HOUR, later(elapsed)) is within


@pytest.mark.parametrize(
    "attempt",
    [
        pytest.param(
            ActionAttempt.failed(REQUEST, "send-welcome", SENT_AT, "smtp timeout"), id="failed"
        ),
        pytest.param(ActionAttempt.skipped(REQUEST, "send-welcome", SENT_AT), id="skipped"),
    ],
)
def test_failed_or_skipped_attempt_does_not_start_a_cooldown(attempt: ActionAttempt) -> None:
    assert not attempt.is_within_cooldown(ONE_HOUR, later(timedelta(minutes=1)))
