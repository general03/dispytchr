from datetime import timedelta

import pytest

from dispytchr.application.ports.inbound.capture_request import (
    CaptureRequestPort,
    IncomingCustomerRequest,
)
from dispytchr.application.use_cases.capture_request import CaptureRequest
from dispytchr.domain.errors import InvalidEmail, UnknownSource
from dispytchr.domain.model.contact import ConsentPurpose, Contact
from dispytchr.domain.model.identifiers import SourceId
from dispytchr.domain.model.pending_action import PendingAction
from dispytchr.domain.model.source import Source
from tests.unit.fakes import (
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
def observer() -> FakeCaptureObserver:
    return FakeCaptureObserver()


def capture_for(
    store: FakeStore,
    clock: FixedClock,
    source: Source,
    observer: FakeCaptureObserver | None = None,
) -> CaptureRequestPort:
    return CaptureRequest(
        sources=FakeSourceCatalog([source]),
        unit_of_work=store.unit_of_work,
        clock=clock,
        ids=SequentialIds(),
        observer=observer or FakeCaptureObserver(),
    )


@pytest.fixture
def capture(
    store: FakeStore,
    clock: FixedClock,
    observer: FakeCaptureObserver,
) -> CaptureRequestPort:
    return capture_for(store, clock, example_source(), observer)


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


# Queued actions


@pytest.fixture
def welcome_capture(
    store: FakeStore, clock: FixedClock, observer: FakeCaptureObserver
) -> CaptureRequestPort:
    return capture_for(store, clock, example_source(actions=(welcome_action(),)), observer)


def test_source_without_action_queues_nothing(
    capture: CaptureRequestPort, store: FakeStore
) -> None:
    submit(capture, "alice@example.com")

    assert store.queued() == []


def test_actions_are_queued_in_declared_order_and_due_now(
    store: FakeStore, clock: FixedClock
) -> None:
    actions = (welcome_action("first"), welcome_action("second"))
    capture = capture_for(store, clock, example_source(actions=actions))

    result = capture.execute(IncomingCustomerRequest("example-signup", "alice@example.com"))

    assert store.queued() == [
        PendingAction.queue(result.request_id, "first", 0, clock.now()),
        PendingAction.queue(result.request_id, "second", 1, clock.now()),
    ]


def test_actions_are_queued_but_not_run_nor_attempted(
    welcome_capture: CaptureRequestPort, store: FakeStore
) -> None:
    submit(welcome_capture, "alice@example.com")

    assert len(store.queued()) == 1
    assert store.attempts == []


def test_each_request_queues_its_own_actions(
    welcome_capture: CaptureRequestPort, store: FakeStore
) -> None:
    submit(welcome_capture, "alice@example.com")
    submit(welcome_capture, "alice@example.com")

    assert [p.request_id for p in store.queued()] == [r.id for r in store.requests]


def test_storage_failure_queues_nothing(
    welcome_capture: CaptureRequestPort, store: FakeStore
) -> None:
    store.fail_on_add_request = True

    with pytest.raises(StorageFailure):
        submit(welcome_capture, "alice@example.com")

    assert store.queued() == []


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


def test_nothing_is_reported_when_storage_fails(
    welcome_capture: CaptureRequestPort, store: FakeStore, observer: FakeCaptureObserver
) -> None:
    store.fail_on_add_request = True

    with pytest.raises(StorageFailure):
        submit(welcome_capture, "alice@example.com")

    assert observer.captured == []


def test_nothing_is_reported_for_an_invalid_email(
    capture: CaptureRequestPort, observer: FakeCaptureObserver
) -> None:
    with pytest.raises(InvalidEmail):
        submit(capture, "not-an-email")

    assert observer.captured == []
