from datetime import timedelta

import pytest

from dispytchr.application.ports.inbound.capture_request import (
    CaptureRequestPort,
    IncomingCustomerRequest,
)
from dispytchr.application.ports.inbound.run_pending_actions import RunPendingActionsPort
from dispytchr.application.use_cases.capture_request import CaptureRequest
from dispytchr.application.use_cases.run_pending_actions import (
    LEASE,
    NO_LONGER_DECLARED,
    RunPendingActions,
)
from dispytchr.domain.model.action import Action, NotificationAction
from dispytchr.domain.model.action_attempt import ActionAttempt, AttemptOutcome
from dispytchr.domain.model.email import Email
from dispytchr.domain.model.identifiers import RequestId, SourceId
from dispytchr.domain.model.pending_action import RETRY_POLICY
from tests.unit.fakes import (
    FakeActionDispatcher,
    FakeCaptureObserver,
    FakeSourceCatalog,
    FakeStore,
    FixedClock,
    SequentialIds,
    example_source,
    welcome_action,
)

SOURCE = SourceId("example-signup")


@pytest.fixture
def store() -> FakeStore:
    return FakeStore()


@pytest.fixture
def clock() -> FixedClock:
    return FixedClock()


@pytest.fixture
def dispatcher() -> FakeActionDispatcher:
    return FakeActionDispatcher()


@pytest.fixture
def observer() -> FakeCaptureObserver:
    return FakeCaptureObserver()


class Setup:
    """Captures requests and runs their actions over the same fake store."""

    def __init__(
        self,
        store: FakeStore,
        clock: FixedClock,
        dispatcher: FakeActionDispatcher,
        observer: FakeCaptureObserver,
        actions: tuple[Action, ...],
    ) -> None:
        self.catalog = FakeSourceCatalog([example_source(actions=actions)])
        self.capture: CaptureRequestPort = CaptureRequest(
            sources=self.catalog,
            unit_of_work=store.unit_of_work,
            clock=clock,
            ids=SequentialIds(),
            observer=FakeCaptureObserver(),
        )
        self.worker: RunPendingActionsPort = RunPendingActions(
            sources=self.catalog,
            unit_of_work=store.unit_of_work,
            clock=clock,
            actions=dispatcher,
            observer=observer,
        )

    def submit(self, email: str) -> RequestId:
        return self.capture.execute(IncomingCustomerRequest("example-signup", email)).request_id

    def drain(self) -> int:
        """Run every due action, like `dispytchr-worker --once`; returns how many ran."""
        count = 0
        while self.worker.run_next():
            count += 1
        return count


@pytest.fixture
def setup(
    store: FakeStore,
    clock: FixedClock,
    dispatcher: FakeActionDispatcher,
    observer: FakeCaptureObserver,
) -> Setup:
    return Setup(store, clock, dispatcher, observer, (welcome_action(),))


def outcomes(store: FakeStore, request_id: RequestId) -> list[tuple[str, AttemptOutcome]]:
    return [(a.action_name, a.outcome) for a in store.attempts if a.request_id == request_id]


def test_nothing_to_run(setup: Setup, dispatcher: FakeActionDispatcher) -> None:
    assert setup.worker.run_next() is False
    assert dispatcher.runs == []


def test_queued_action_is_run_and_finished(
    setup: Setup, store: FakeStore, dispatcher: FakeActionDispatcher, clock: FixedClock
) -> None:
    request_id = setup.submit("Alice@example.com")

    assert setup.worker.run_next() is True

    assert dispatcher.runs == [("send-welcome", Email("alice@example.com"))]
    assert dispatcher.requests == [request_id]
    assert store.attempts == [ActionAttempt.succeeded(request_id, "send-welcome", clock.now())]
    assert store.queued() == []
    assert setup.worker.run_next() is False


def test_first_tries_follow_the_declared_order_and_a_failure_does_not_stop_the_next(
    store: FakeStore, clock: FixedClock, observer: FakeCaptureObserver
) -> None:
    dispatcher = FakeActionDispatcher(failing={"first"})
    setup = Setup(
        store, clock, dispatcher, observer, (welcome_action("first"), welcome_action("second"))
    )
    request_id = setup.submit("alice@example.com")

    setup.drain()

    assert [name for name, _ in dispatcher.runs] == ["first", "second"]
    assert outcomes(store, request_id) == [("second", AttemptOutcome.SUCCEEDED)]
    assert [p.action_name for p in store.queued()] == ["first"]


# Retries


def test_failed_try_is_rescheduled_without_an_attempt(
    setup: Setup,
    store: FakeStore,
    dispatcher: FakeActionDispatcher,
    clock: FixedClock,
    observer: FakeCaptureObserver,
) -> None:
    dispatcher.failing = {"send-welcome"}
    setup.submit("alice@example.com")

    setup.drain()

    assert store.attempts == []
    [pending] = store.queued()
    assert (pending.tries, pending.last_error) == (1, "smtp connection refused")
    assert pending.due_at.value == clock.now().value + timedelta(minutes=1)
    assert observer.failed_tries == [(SOURCE, pending)]


def test_retry_waits_for_its_delay(
    setup: Setup, dispatcher: FakeActionDispatcher, clock: FixedClock
) -> None:
    dispatcher.failing = {"send-welcome"}
    setup.submit("alice@example.com")
    setup.drain()

    clock.advance(timedelta(seconds=59))
    assert setup.drain() == 0
    clock.advance(timedelta(seconds=1))
    assert setup.drain() == 1


def test_succeeds_on_a_retry(
    setup: Setup, store: FakeStore, dispatcher: FakeActionDispatcher, clock: FixedClock
) -> None:
    dispatcher.failing = {"send-welcome"}
    request_id = setup.submit("alice@example.com")
    setup.drain()
    dispatcher.failing = set()
    clock.advance(timedelta(minutes=1))

    setup.drain()

    assert outcomes(store, request_id) == [("send-welcome", AttemptOutcome.SUCCEEDED)]
    assert store.queued() == []


def test_last_failed_try_finishes_the_action_as_failed(
    setup: Setup,
    store: FakeStore,
    dispatcher: FakeActionDispatcher,
    clock: FixedClock,
    observer: FakeCaptureObserver,
) -> None:
    dispatcher.failing = {"send-welcome"}
    request_id = setup.submit("alice@example.com")

    for _ in range(RETRY_POLICY.max_tries):
        setup.drain()
        clock.advance(timedelta(hours=1))

    assert len(dispatcher.runs) == RETRY_POLICY.max_tries
    [attempt] = store.attempts
    assert (attempt.request_id, attempt.outcome, attempt.error_summary) == (
        request_id,
        AttemptOutcome.FAILED,
        "smtp connection refused",
    )
    assert store.queued() == []
    assert observer.attempts == [(SOURCE, attempt)]
    assert len(observer.failed_tries) == RETRY_POLICY.max_tries - 1
    assert setup.drain() == 0


def test_cooldown_is_checked_again_on_a_retry(
    setup: Setup, store: FakeStore, dispatcher: FakeActionDispatcher, clock: FixedClock
) -> None:
    dispatcher.failing = {"send-welcome"}
    first = setup.submit("alice@example.com")
    setup.drain()
    dispatcher.failing = set()
    second = setup.submit("alice@example.com")
    setup.drain()
    clock.advance(timedelta(minutes=1))

    setup.drain()

    assert len(dispatcher.runs) == 2
    assert outcomes(store, second) == [("send-welcome", AttemptOutcome.SUCCEEDED)]
    assert outcomes(store, first) == [("send-welcome", AttemptOutcome.SKIPPED)]


def test_claimed_action_is_free_again_after_its_lease(
    setup: Setup, store: FakeStore, clock: FixedClock
) -> None:
    setup.submit("alice@example.com")
    # A worker claims the action, then dies before finishing it.
    with store.unit_of_work() as uow:
        assert uow.pending_actions.claim_due(clock.now(), LEASE) is not None
        uow.commit()

    assert setup.drain() == 0
    clock.advance(LEASE + timedelta(seconds=1))
    assert setup.drain() == 1


# Cooldown


def test_action_within_its_cooldown_is_skipped(
    setup: Setup, store: FakeStore, dispatcher: FakeActionDispatcher, clock: FixedClock
) -> None:
    setup.submit("alice@example.com")
    setup.drain()
    clock.advance(timedelta(minutes=10))

    second = setup.submit("ALICE@example.com")
    setup.drain()

    assert len(dispatcher.runs) == 1
    assert outcomes(store, second) == [("send-welcome", AttemptOutcome.SKIPPED)]
    assert store.queued() == []


def test_action_without_cooldown_runs_for_every_request_of_a_contact(
    store: FakeStore,
    clock: FixedClock,
    dispatcher: FakeActionDispatcher,
    observer: FakeCaptureObserver,
) -> None:
    setup = Setup(store, clock, dispatcher, observer, (NotificationAction("notify-team"),))
    first = setup.submit("alice@example.com")
    setup.drain()
    clock.advance(timedelta(minutes=1))

    second = setup.submit("alice@example.com")
    setup.drain()

    assert dispatcher.requests == [first, second]
    assert outcomes(store, second) == [("notify-team", AttemptOutcome.SUCCEEDED)]


def test_cooldown_is_per_contact(setup: Setup, dispatcher: FakeActionDispatcher) -> None:
    setup.submit("alice@example.com")
    setup.submit("bob@example.com")

    setup.drain()

    assert [email.value for _, email in dispatcher.runs] == [
        "alice@example.com",
        "bob@example.com",
    ]


def test_skipped_attempt_does_not_extend_the_cooldown(
    setup: Setup, dispatcher: FakeActionDispatcher, clock: FixedClock
) -> None:
    for minutes in (0, 50, 20):
        clock.advance(timedelta(minutes=minutes))
        setup.submit("alice@example.com")
        setup.drain()

    assert len(dispatcher.runs) == 2


def test_action_is_sent_again_after_the_cooldown(
    setup: Setup, store: FakeStore, dispatcher: FakeActionDispatcher, clock: FixedClock
) -> None:
    setup.submit("alice@example.com")
    setup.drain()
    clock.advance(timedelta(hours=2))

    second = setup.submit("alice@example.com")
    setup.drain()

    assert len(dispatcher.runs) == 2
    assert outcomes(store, second) == [("send-welcome", AttemptOutcome.SUCCEEDED)]


# Sources changed since the capture


def test_action_no_longer_declared_is_finished_as_failed(
    store: FakeStore,
    clock: FixedClock,
    dispatcher: FakeActionDispatcher,
    observer: FakeCaptureObserver,
) -> None:
    before = Setup(store, clock, dispatcher, observer, (welcome_action("old-name"),))
    request_id = before.submit("alice@example.com")
    after = Setup(store, clock, dispatcher, observer, (welcome_action("new-name"),))

    after.drain()

    assert dispatcher.runs == []
    [attempt] = store.attempts
    assert (attempt.request_id, attempt.error_summary) == (request_id, NO_LONGER_DECLARED)
    assert store.queued() == []


# Observation


def test_each_finished_action_is_reported_with_its_source(
    setup: Setup,
    store: FakeStore,
    dispatcher: FakeActionDispatcher,
    observer: FakeCaptureObserver,
) -> None:
    setup.submit("alice@example.com")
    setup.submit("alice@example.com")
    setup.drain()

    assert observer.attempts == [(SOURCE, a) for a in store.attempts]
    assert [a.outcome for _, a in observer.attempts] == [
        AttemptOutcome.SUCCEEDED,
        AttemptOutcome.SKIPPED,
    ]


def test_action_of_a_source_no_longer_served_is_finished_as_failed(
    setup: Setup,
    store: FakeStore,
    clock: FixedClock,
    dispatcher: FakeActionDispatcher,
    observer: FakeCaptureObserver,
) -> None:
    request_id = setup.submit("alice@example.com")
    worker = RunPendingActions(
        sources=FakeSourceCatalog([]),
        unit_of_work=store.unit_of_work,
        clock=clock,
        actions=dispatcher,
        observer=observer,
    )

    assert worker.run_next() is True

    assert dispatcher.runs == []
    [attempt] = store.attempts
    assert (attempt.request_id, attempt.error_summary) == (request_id, NO_LONGER_DECLARED)
    assert store.queued() == []
