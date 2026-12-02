from datetime import UTC, datetime, timedelta
from uuid import UUID

import pytest

from dispytchr.domain.errors import InvalidAction
from dispytchr.domain.model.identifiers import RequestId
from dispytchr.domain.model.pending_action import RETRY_POLICY, PendingAction, RetryPolicy
from dispytchr.domain.model.timestamp import Timestamp

REQUEST = RequestId(UUID(int=1))
NOW = Timestamp(datetime(2026, 12, 2, 12, 0, tzinfo=UTC))


def minutes_later(minutes: float) -> Timestamp:
    return Timestamp(NOW.value + timedelta(minutes=minutes))


@pytest.mark.parametrize(
    ("failed_tries", "delay"),
    [
        (1, timedelta(minutes=1)),
        (2, timedelta(minutes=2)),
        (3, timedelta(minutes=4)),
        (4, timedelta(minutes=8)),
    ],
)
def test_delay_doubles_after_each_failure(failed_tries: int, delay: timedelta) -> None:
    assert RETRY_POLICY.delay_after(failed_tries) == delay


def test_delay_is_capped() -> None:
    assert RETRY_POLICY.delay_after(20) == timedelta(hours=1)


def test_default_policy_allows_five_tries() -> None:
    assert RETRY_POLICY.max_tries == 5


@pytest.mark.parametrize(
    ("max_tries", "first", "last"),
    [
        (0, timedelta(minutes=1), timedelta(hours=1)),
        (5, timedelta(0), timedelta(hours=1)),
        (5, timedelta(hours=2), timedelta(hours=1)),
    ],
)
def test_invalid_policy(max_tries: int, first: timedelta, last: timedelta) -> None:
    with pytest.raises(InvalidAction):
        RetryPolicy(max_tries, first, last)


def test_queued_action_is_due_now_and_never_tried() -> None:
    pending = PendingAction.queue(REQUEST, "send-welcome", 0, NOW)

    assert (pending.due_at, pending.tries, pending.last_error) == (NOW, 0, None)


def test_first_failure_reschedules_one_minute_later() -> None:
    pending = PendingAction.queue(REQUEST, "send-welcome", 0, NOW)

    retried = pending.record_failure("smtp timeout", NOW)

    assert retried is not None
    assert (retried.tries, retried.due_at, retried.last_error) == (
        1,
        minutes_later(1),
        "smtp timeout",
    )


def test_each_failure_waits_longer() -> None:
    pending: PendingAction | None = PendingAction.queue(REQUEST, "send-welcome", 0, NOW)
    due_times = []
    for _ in range(4):
        assert pending is not None
        pending = pending.record_failure("smtp timeout", NOW)
        assert pending is not None
        due_times.append(pending.due_at)

    assert due_times == [minutes_later(1), minutes_later(2), minutes_later(4), minutes_later(8)]


def test_last_try_failure_finishes_the_action() -> None:
    pending = PendingAction(REQUEST, "send-welcome", 0, NOW, tries=4, last_error="smtp timeout")

    assert pending.record_failure("smtp timeout", NOW) is None


def test_failed_tries_need_an_error_summary() -> None:
    with pytest.raises(InvalidAction):
        PendingAction(REQUEST, "send-welcome", 0, NOW, tries=1)
    with pytest.raises(InvalidAction):
        PendingAction(REQUEST, "send-welcome", 0, NOW, last_error="smtp timeout")


@pytest.mark.parametrize(("name", "position"), [("", 0), ("send-welcome", -1)])
def test_invalid_pending_action(name: str, position: int) -> None:
    with pytest.raises(InvalidAction):
        PendingAction.queue(REQUEST, name, position, NOW)
