from datetime import timedelta

import pytest

from dispytchr.application.ports.inbound.capture_request import (
    CaptureRequestPort,
    IncomingCustomerRequest,
)
from dispytchr.application.use_cases.capture_request import CaptureRequest
from dispytchr.domain.errors import InvalidEmail, UnknownSource
from dispytchr.domain.model.action_attempt import ActionAttempt, AttemptOutcome
from dispytchr.domain.model.contact import ConsentPurpose, Contact
from dispytchr.domain.model.email import Email
from dispytchr.domain.model.identifiers import SourceId
from dispytchr.domain.model.source import Source
from tests.unit.fakes import (
    FakeActionDispatcher,
    FakeCaptureObserver,
    FakeSourceCatalog,
    FakeStore,
    FixedClock,
    SequentialIds,
    StorageFailure,
    example_source,
    welcome_action,
)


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


def capture_for(
    store: FakeStore,
    clock: FixedClock,
    dispatcher: FakeActionDispatcher,
    source: Source,
    observer: FakeCaptureObserver | None = None,
) -> CaptureRequestPort:
    return CaptureRequest(
        sources=FakeSourceCatalog([source]),
        unit_of_work=store.unit_of_work,
        clock=clock,
        ids=SequentialIds(),
        actions=dispatcher,
        observer=observer or FakeCaptureObserver(),
    )


@pytest.fixture
def capture(
    store: FakeStore,
    clock: FixedClock,
    dispatcher: FakeActionDispatcher,
    observer: FakeCaptureObserver,
) -> CaptureRequestPort:
    return capture_for(store, clock, dispatcher, example_source(), observer)


def submit(capture: CaptureRequestPort, email: str, consent: bool = False) -> None:
    capture.execute(IncomingCustomerRequest("example-signup", email, newsletter_consent=consent))


def only_contact(store: FakeStore) -> Contact:
    assert len(store.contacts) == 1
    return next(iter(store.contacts.values()))


def test_new_contact_is_created_with_its_request(
    capture: CaptureRequestPort, store: FakeStore, clock: FixedClock
) -> None:
    result = capture.execute(IncomingCustomerRequest("example-signup", "  Alice@Example.COM "))

    contact = only_contact(store)
    assert contact.email.value == "alice@example.com"
    assert contact.first_seen_at == clock.now()
    [request] = store.requests
    assert request.id == result.request_id
    assert request.contact_id == contact.id
    assert request.source_id == SourceId("example-signup")
    assert request.received_at == clock.now()
    assert dict(request.payload) == {
        "email": "  Alice@Example.COM ",
        "newsletter_consent": False,
    }


def test_returning_contact_is_reused(
    capture: CaptureRequestPort, store: FakeStore, clock: FixedClock
) -> None:
    submit(capture, "alice@example.com")
    first_seen = clock.now()
    clock.advance(timedelta(days=1))

    submit(capture, "ALICE@example.com")

    contact = only_contact(store)
    assert contact.first_seen_at == first_seen
    assert [r.contact_id for r in store.requests] == [contact.id, contact.id]


def test_history_is_ordered_by_reception(
    capture: CaptureRequestPort, store: FakeStore, clock: FixedClock
) -> None:
    for _ in range(3):
        submit(capture, "alice@example.com")
        clock.advance(timedelta(minutes=1))

    contact = only_contact(store)
    history = store.unit_of_work().requests.list_for_contact(contact.id)
    assert len(history) == 3
    assert [r.received_at for r in history] == sorted(r.received_at for r in history)


def test_consent_given_is_recorded_with_its_proof(
    capture: CaptureRequestPort, store: FakeStore, clock: FixedClock
) -> None:
    result = capture.execute(
        IncomingCustomerRequest("example-signup", "alice@example.com", newsletter_consent=True)
    )

    consent = only_contact(store).active_consent(ConsentPurpose.NEWSLETTER)
    assert consent is not None
    [proof] = consent.proofs
    assert proof.request_id == result.request_id
    assert proof.source_id == SourceId("example-signup")
    assert proof.granted_at == clock.now()
    assert proof.wording_version == "2026-11-v1"


def test_no_consent_given(capture: CaptureRequestPort, store: FakeStore) -> None:
    submit(capture, "alice@example.com", consent=False)

    assert only_contact(store).active_consent(ConsentPurpose.NEWSLETTER) is None


def test_unchecked_box_does_not_withdraw_consent(
    capture: CaptureRequestPort, store: FakeStore
) -> None:
    submit(capture, "alice@example.com", consent=True)
    submit(capture, "alice@example.com", consent=False)

    consent = only_contact(store).active_consent(ConsentPurpose.NEWSLETTER)
    assert consent is not None
    assert len(consent.proofs) == 1


def test_renewed_consent_appends_the_new_request_as_proof(
    capture: CaptureRequestPort, store: FakeStore
) -> None:
    submit(capture, "alice@example.com", consent=True)
    submit(capture, "alice@example.com", consent=True)

    consent = only_contact(store).active_consent(ConsentPurpose.NEWSLETTER)
    assert consent is not None
    assert [p.request_id for p in consent.proofs] == [r.id for r in store.requests]


@pytest.mark.parametrize("source_id", ["unknown", "Not A Valid Id"])
def test_unknown_source_stores_nothing(
    capture: CaptureRequestPort, store: FakeStore, source_id: str
) -> None:
    with pytest.raises(UnknownSource):
        capture.execute(IncomingCustomerRequest(source_id, "alice@example.com"))

    assert store.commits == 0


def test_invalid_email_stores_nothing(capture: CaptureRequestPort, store: FakeStore) -> None:
    with pytest.raises(InvalidEmail):
        submit(capture, "not-an-email")

    assert store.commits == 0


def test_storage_failure_rolls_back_the_contact_change(
    capture: CaptureRequestPort, store: FakeStore
) -> None:
    submit(capture, "alice@example.com", consent=False)
    store.fail_on_add_request = True

    with pytest.raises(StorageFailure):
        submit(capture, "alice@example.com", consent=True)
    with pytest.raises(StorageFailure):
        submit(capture, "bob@example.com")

    assert only_contact(store).active_consent(ConsentPurpose.NEWSLETTER) is None
    assert len(store.requests) == 1


def test_contact_created_concurrently_is_reused(
    capture: CaptureRequestPort, store: FakeStore
) -> None:
    submit(capture, "alice@example.com")
    store.stale_email_reads = 1

    submit(capture, "alice@example.com", consent=True)

    contact = only_contact(store)
    assert [r.contact_id for r in store.requests] == [contact.id, contact.id]
    assert contact.active_consent(ConsentPurpose.NEWSLETTER) is not None


# Action dispatch


@pytest.fixture
def welcome_capture(
    store: FakeStore,
    clock: FixedClock,
    dispatcher: FakeActionDispatcher,
    observer: FakeCaptureObserver,
) -> CaptureRequestPort:
    return capture_for(
        store, clock, dispatcher, example_source(actions=(welcome_action(),)), observer
    )


def attempts_of(store: FakeStore, request: int) -> list[tuple[str, AttemptOutcome]]:
    request_id = store.requests[request].id
    return [(a.action_name, a.outcome) for a in store.attempts if a.request_id == request_id]


def test_source_without_action_runs_nothing(
    capture: CaptureRequestPort, store: FakeStore, dispatcher: FakeActionDispatcher
) -> None:
    result = capture.execute(IncomingCustomerRequest("example-signup", "alice@example.com"))

    assert dispatcher.runs == []
    assert store.attempts == []
    assert result.any_failed is False


def test_successful_action_is_recorded(
    welcome_capture: CaptureRequestPort,
    store: FakeStore,
    dispatcher: FakeActionDispatcher,
    clock: FixedClock,
) -> None:
    result = welcome_capture.execute(
        IncomingCustomerRequest("example-signup", "Alice@example.com", newsletter_consent=False)
    )

    assert dispatcher.runs == [("send-welcome", Email("alice@example.com"))]
    assert store.attempts == [
        ActionAttempt.succeeded(result.request_id, "send-welcome", clock.now())
    ]
    assert result.any_failed is False


def test_failed_action_is_recorded_and_the_capture_kept(
    welcome_capture: CaptureRequestPort, store: FakeStore, dispatcher: FakeActionDispatcher
) -> None:
    dispatcher.failing = {"send-welcome"}

    result = welcome_capture.execute(IncomingCustomerRequest("example-signup", "alice@example.com"))

    assert result.any_failed is True
    [attempt] = store.attempts
    assert attempt.outcome is AttemptOutcome.FAILED
    assert attempt.error_summary == "smtp connection refused"
    assert store.contact_by_email("alice@example.com") is not None
    assert [r.id for r in store.requests] == [result.request_id]


def test_actions_run_in_order_and_a_failure_does_not_stop_the_next_one(
    store: FakeStore, clock: FixedClock
) -> None:
    dispatcher = FakeActionDispatcher(failing={"first"})
    actions = (welcome_action("first"), welcome_action("second"))
    capture = capture_for(store, clock, dispatcher, example_source(actions=actions))

    result = capture.execute(IncomingCustomerRequest("example-signup", "alice@example.com"))

    assert [name for name, _ in dispatcher.runs] == ["first", "second"]
    assert attempts_of(store, 0) == [
        ("first", AttemptOutcome.FAILED),
        ("second", AttemptOutcome.SUCCEEDED),
    ]
    assert result.any_failed is True


def test_storage_failure_means_no_action(
    welcome_capture: CaptureRequestPort, store: FakeStore, dispatcher: FakeActionDispatcher
) -> None:
    store.fail_on_add_request = True

    with pytest.raises(StorageFailure):
        welcome_capture.execute(IncomingCustomerRequest("example-signup", "alice@example.com"))

    assert dispatcher.runs == []
    assert store.attempts == []


def test_action_within_its_cooldown_is_skipped(
    welcome_capture: CaptureRequestPort,
    store: FakeStore,
    dispatcher: FakeActionDispatcher,
    clock: FixedClock,
) -> None:
    submit(welcome_capture, "alice@example.com")
    clock.advance(timedelta(minutes=10))

    result = welcome_capture.execute(IncomingCustomerRequest("example-signup", "ALICE@example.com"))

    assert len(dispatcher.runs) == 1
    assert attempts_of(store, 1) == [("send-welcome", AttemptOutcome.SKIPPED)]
    assert result.any_failed is False


def test_cooldown_is_per_contact(
    welcome_capture: CaptureRequestPort, dispatcher: FakeActionDispatcher
) -> None:
    submit(welcome_capture, "alice@example.com")
    submit(welcome_capture, "bob@example.com")

    assert [email.value for _, email in dispatcher.runs] == [
        "alice@example.com",
        "bob@example.com",
    ]


def test_skipped_attempt_does_not_extend_the_cooldown(
    welcome_capture: CaptureRequestPort, dispatcher: FakeActionDispatcher, clock: FixedClock
) -> None:
    submit(welcome_capture, "alice@example.com")
    clock.advance(timedelta(minutes=50))
    submit(welcome_capture, "alice@example.com")
    clock.advance(timedelta(minutes=20))

    submit(welcome_capture, "alice@example.com")

    assert len(dispatcher.runs) == 2


def test_action_is_sent_again_after_the_cooldown(
    welcome_capture: CaptureRequestPort,
    store: FakeStore,
    dispatcher: FakeActionDispatcher,
    clock: FixedClock,
) -> None:
    submit(welcome_capture, "alice@example.com")
    clock.advance(timedelta(hours=2))

    submit(welcome_capture, "alice@example.com")

    assert len(dispatcher.runs) == 2
    assert attempts_of(store, 1) == [("send-welcome", AttemptOutcome.SUCCEEDED)]


def test_action_is_sent_again_after_a_failed_attempt(
    welcome_capture: CaptureRequestPort,
    store: FakeStore,
    dispatcher: FakeActionDispatcher,
    clock: FixedClock,
) -> None:
    dispatcher.failing = {"send-welcome"}
    submit(welcome_capture, "alice@example.com")
    dispatcher.failing = set()
    clock.advance(timedelta(minutes=1))

    result = welcome_capture.execute(IncomingCustomerRequest("example-signup", "alice@example.com"))

    assert len(dispatcher.runs) == 2
    assert attempts_of(store, 1) == [("send-welcome", AttemptOutcome.SUCCEEDED)]
    assert result.any_failed is False


# Observation


def test_capture_is_reported_once(
    capture: CaptureRequestPort, observer: FakeCaptureObserver
) -> None:
    result = capture.execute(IncomingCustomerRequest("example-signup", "alice@example.com"))

    assert observer.captured == [result.request_id]
    assert observer.attempts == []


def test_contact_created_concurrently_is_reported_once(
    capture: CaptureRequestPort, store: FakeStore, observer: FakeCaptureObserver
) -> None:
    submit(capture, "alice@example.com")
    store.stale_email_reads = 1

    submit(capture, "alice@example.com")

    assert observer.captured == [r.id for r in store.requests]


def test_each_attempt_outcome_is_reported_with_its_source(
    welcome_capture: CaptureRequestPort,
    store: FakeStore,
    dispatcher: FakeActionDispatcher,
    observer: FakeCaptureObserver,
) -> None:
    submit(welcome_capture, "alice@example.com")
    submit(welcome_capture, "alice@example.com")
    dispatcher.failing = {"send-welcome"}
    submit(welcome_capture, "bob@example.com")

    assert observer.attempts == [(SourceId("example-signup"), a) for a in store.attempts]
    assert [a.outcome for _, a in observer.attempts] == [
        AttemptOutcome.SUCCEEDED,
        AttemptOutcome.SKIPPED,
        AttemptOutcome.FAILED,
    ]


def test_nothing_is_reported_when_storage_fails(
    welcome_capture: CaptureRequestPort, store: FakeStore, observer: FakeCaptureObserver
) -> None:
    store.fail_on_add_request = True

    with pytest.raises(StorageFailure):
        submit(welcome_capture, "alice@example.com")

    assert observer.captured == []
    assert observer.attempts == []


def test_nothing_is_reported_for_an_invalid_email(
    capture: CaptureRequestPort, observer: FakeCaptureObserver
) -> None:
    with pytest.raises(InvalidEmail):
        submit(capture, "not-an-email")

    assert observer.captured == []
