from datetime import UTC, datetime, timedelta
from uuid import UUID

import pytest
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import Engine, func, select
from sqlalchemy.exc import IntegrityError

from dispytchr.adapters.outbound.postgres import SqlUnitOfWork, SqlUnitOfWorkFactory
from dispytchr.adapters.outbound.postgres.tables import (
    action_attempts,
    consents,
    contacts,
    customer_requests,
    metadata,
    pending_actions,
)
from dispytchr.application.ports.inbound.capture_request import IncomingCustomerRequest
from dispytchr.application.ports.outbound.storage import ContactAlreadyExists, UnitOfWorkFactory
from dispytchr.application.use_cases.capture_request import CaptureRequest
from dispytchr.application.use_cases.run_pending_actions import LEASE, RunPendingActions
from dispytchr.domain.model.action_attempt import ActionAttempt, AttemptOutcome
from dispytchr.domain.model.contact import ConsentProof, ConsentPurpose, Contact
from dispytchr.domain.model.customer_request import CustomerRequest
from dispytchr.domain.model.email import Email
from dispytchr.domain.model.identifiers import ConsentId, ContactId, RequestId, SourceId
from dispytchr.domain.model.pending_action import PendingAction
from dispytchr.domain.model.timestamp import Timestamp
from tests.unit.fakes import (
    FakeActionDispatcher,
    FakeCaptureObserver,
    FakeSourceCatalog,
    FixedClock,
    SequentialIds,
    example_source,
    welcome_action,
)

pytestmark = pytest.mark.integration

NOW = Timestamp(datetime(2026, 11, 9, 12, 0, tzinfo=UTC))
SOURCE = SourceId("example-signup")


def uuid(n: int) -> UUID:
    return UUID(int=n)


def alice() -> Contact:
    return Contact.new(ContactId(uuid(1)), Email.parse("alice@example.com"), NOW)


def request_for(contact: Contact, n: int, at: Timestamp = NOW) -> CustomerRequest:
    return CustomerRequest.receive(
        id=RequestId(uuid(100 + n)),
        contact_id=contact.id,
        source_id=SOURCE,
        received_at=at,
        payload={"email": "Alice@example.com", "newsletter_consent": True},
    )


def proof_for(request: CustomerRequest, n: int) -> ConsentProof:
    return ConsentProof(
        id=ConsentId(uuid(200 + n)),
        granted_at=request.received_at,
        source_id=request.source_id,
        request_id=request.id,
        wording_version="2026-11-v1",
    )


def count(engine: Engine, table: object) -> int:
    with engine.connect() as connection:
        return connection.execute(select(func.count()).select_from(table)).scalar_one()  # type: ignore[arg-type]


def test_migrations_match_table_definitions(engine: Engine) -> None:
    with engine.connect() as connection:
        diff = compare_metadata(MigrationContext.configure(connection), metadata)

    assert diff == []


def test_contact_with_consent_and_request_round_trip(unit_of_work: UnitOfWorkFactory) -> None:
    contact = alice()
    request = request_for(contact, 1)
    contact.record_newsletter_consent(proof_for(request, 1))

    with unit_of_work() as uow:
        uow.contacts.save(contact)
        uow.requests.add(request)
        uow.commit()

    with unit_of_work() as uow:
        loaded = uow.contacts.get_by_email(Email("alice@example.com"))
        history = uow.requests.list_for_contact(contact.id)

    assert loaded == contact
    assert history == [request]
    assert dict(history[0].payload) == {"email": "Alice@example.com", "newsletter_consent": True}


def test_unknown_email_returns_none(unit_of_work: UnitOfWorkFactory) -> None:
    with unit_of_work() as uow:
        assert uow.contacts.get_by_email(Email("nobody@example.com")) is None


def test_saving_again_appends_only_new_proofs(unit_of_work: UnitOfWorkFactory) -> None:
    contact = alice()
    first = request_for(contact, 1)
    contact.record_newsletter_consent(proof_for(first, 1))
    with unit_of_work() as uow:
        uow.contacts.save(contact)
        uow.requests.add(first)
        uow.commit()

    with unit_of_work() as uow:
        loaded = uow.contacts.get_by_email(contact.email)
        assert loaded is not None
        second = request_for(loaded, 2, at=Timestamp(NOW.value + timedelta(days=1)))
        loaded.record_newsletter_consent(proof_for(second, 2))
        uow.contacts.save(loaded)
        uow.requests.add(second)
        uow.commit()

    with unit_of_work() as uow:
        reloaded = uow.contacts.get_by_email(contact.email)
    assert reloaded is not None
    consent = reloaded.consents[ConsentPurpose.NEWSLETTER]
    assert [p.request_id for p in consent.proofs] == [first.id, second.id]


def test_history_is_ordered_by_reception(unit_of_work: UnitOfWorkFactory) -> None:
    contact = alice()
    requests = [
        request_for(contact, n, at=Timestamp(NOW.value - timedelta(hours=n))) for n in range(3)
    ]
    with unit_of_work() as uow:
        uow.contacts.save(contact)
        for request in requests:
            uow.requests.add(request)
        uow.commit()

    with unit_of_work() as uow:
        history = uow.requests.list_for_contact(contact.id)

    assert history == sorted(requests, key=lambda r: r.received_at)


def test_leaving_without_commit_rolls_back(engine: Engine, unit_of_work: UnitOfWorkFactory) -> None:
    contact = alice()
    with unit_of_work() as uow:
        uow.contacts.save(contact)
        uow.requests.add(request_for(contact, 1))

    assert count(engine, contacts) == count(engine, customer_requests) == 0


def test_failure_after_contact_change_persists_nothing(
    engine: Engine, unit_of_work: UnitOfWorkFactory
) -> None:
    contact = alice()
    request = request_for(contact, 1)
    with unit_of_work() as uow:
        uow.contacts.save(contact)
        uow.requests.add(request)
        uow.commit()

    def add_consent_then_fail() -> None:
        with unit_of_work() as uow:
            loaded = uow.contacts.get_by_email(contact.email)
            assert loaded is not None
            loaded.record_newsletter_consent(proof_for(request_for(contact, 2), 2))
            uow.contacts.save(loaded)
            uow.requests.add(request)  # same id: violates the primary key
            uow.commit()

    with pytest.raises(IntegrityError):
        add_consent_then_fail()

    assert count(engine, consents) == 0
    assert count(engine, customer_requests) == 1


def test_consent_must_reference_a_stored_request(unit_of_work: UnitOfWorkFactory) -> None:
    contact = alice()
    contact.record_newsletter_consent(proof_for(request_for(contact, 1), 1))

    def save_and_commit() -> None:
        with unit_of_work() as uow:
            uow.contacts.save(contact)
            uow.commit()

    with pytest.raises(IntegrityError):
        save_and_commit()


def test_email_is_unique(unit_of_work: UnitOfWorkFactory, engine: Engine) -> None:
    with unit_of_work() as uow:
        uow.contacts.save(alice())
        uow.commit()

    twin = Contact.new(ContactId(uuid(2)), Email("alice@example.com"), NOW)
    with pytest.raises(ContactAlreadyExists), unit_of_work() as uow:
        uow.contacts.save(twin)

    assert count(engine, contacts) == 1


def test_repositories_are_unavailable_outside_the_block(engine: Engine) -> None:
    uow = SqlUnitOfWork(engine)

    with pytest.raises(RuntimeError):
        uow.contacts  # noqa: B018
    with pytest.raises(RuntimeError):
        uow.requests  # noqa: B018
    with pytest.raises(RuntimeError):
        uow.attempts  # noqa: B018
    with pytest.raises(RuntimeError):
        uow.pending_actions  # noqa: B018
    with pytest.raises(RuntimeError):
        uow.commit()


def test_capture_use_case_on_postgres(engine: Engine, unit_of_work: UnitOfWorkFactory) -> None:
    capture = CaptureRequest(
        sources=FakeSourceCatalog([example_source()]),
        unit_of_work=unit_of_work,
        clock=FixedClock(),
        ids=SequentialIds(),
        observer=FakeCaptureObserver(),
    )

    capture.execute(
        IncomingCustomerRequest("example-signup", "alice@example.com", newsletter_consent=True)
    )
    capture.execute(
        IncomingCustomerRequest("example-signup", " ALICE@example.com", newsletter_consent=True)
    )
    capture.execute(IncomingCustomerRequest("example-signup", "alice@example.com"))

    assert count(engine, contacts) == 1
    assert count(engine, customer_requests) == 3
    assert count(engine, consents) == 2


def test_factory_builds_a_fresh_unit_of_work(unit_of_work: SqlUnitOfWorkFactory) -> None:
    assert unit_of_work() is not unit_of_work()


# Action attempts


def at(minutes: int) -> Timestamp:
    return Timestamp(NOW.value + timedelta(minutes=minutes))


def store_requests(unit_of_work: UnitOfWorkFactory, contact: Contact, *ns: int) -> None:
    with unit_of_work() as uow:
        uow.contacts.save(contact)
        for n in ns:
            uow.requests.add(request_for(contact, n, at=at(n)))
        uow.commit()


def add_attempts(unit_of_work: UnitOfWorkFactory, *attempts: ActionAttempt) -> None:
    with unit_of_work() as uow:
        for attempt in attempts:
            uow.attempts.add(attempt)
        uow.commit()


def request_id(n: int) -> RequestId:
    return RequestId(uuid(100 + n))


def test_attempt_round_trip(unit_of_work: UnitOfWorkFactory) -> None:
    contact = alice()
    store_requests(unit_of_work, contact, 1)
    sent = ActionAttempt.succeeded(request_id(1), "send-welcome", at(1))

    add_attempts(unit_of_work, sent)

    with unit_of_work() as uow:
        assert uow.attempts.last_success(contact.id, "send-welcome") == sent


def test_last_success_is_the_latest_success_over_all_requests_of_the_contact(
    unit_of_work: UnitOfWorkFactory,
) -> None:
    contact = alice()
    store_requests(unit_of_work, contact, 1, 2, 3, 4)
    latest = ActionAttempt.succeeded(request_id(2), "send-welcome", at(2))
    add_attempts(
        unit_of_work,
        ActionAttempt.succeeded(request_id(1), "send-welcome", at(1)),
        latest,
        ActionAttempt.failed(request_id(3), "send-welcome", at(3), "smtp timeout"),
        ActionAttempt.skipped(request_id(4), "send-welcome", at(4)),
    )

    with unit_of_work() as uow:
        assert uow.attempts.last_success(contact.id, "send-welcome") == latest


def test_last_success_is_per_contact_and_per_action(unit_of_work: UnitOfWorkFactory) -> None:
    contact = alice()
    bob = Contact.new(ContactId(uuid(2)), Email("bob@example.com"), NOW)
    store_requests(unit_of_work, contact, 1)
    store_requests(unit_of_work, bob, 2)
    add_attempts(
        unit_of_work,
        ActionAttempt.succeeded(request_id(1), "other-action", at(1)),
        ActionAttempt.succeeded(request_id(2), "send-welcome", at(2)),
    )

    with unit_of_work() as uow:
        assert uow.attempts.last_success(contact.id, "send-welcome") is None


def test_attempt_must_reference_a_stored_request(unit_of_work: UnitOfWorkFactory) -> None:
    with pytest.raises(IntegrityError):
        add_attempts(unit_of_work, ActionAttempt.succeeded(request_id(9), "send-welcome", NOW))


def test_attempt_stores_no_address(engine: Engine, unit_of_work: UnitOfWorkFactory) -> None:
    contact = alice()
    store_requests(unit_of_work, contact, 1)
    add_attempts(
        unit_of_work, ActionAttempt.failed(request_id(1), "send-welcome", at(1), "smtp timeout")
    )

    with engine.connect() as connection:
        [row] = connection.execute(select(action_attempts)).mappings()

    assert "alice@example.com" not in repr(dict(row))
    assert row["outcome"] == AttemptOutcome.FAILED.value


def test_contact_and_request_are_found_by_id(unit_of_work: UnitOfWorkFactory) -> None:
    contact = alice()
    store_requests(unit_of_work, contact, 1)

    with unit_of_work() as uow:
        assert uow.contacts.get(contact.id).email == contact.email
        assert uow.requests.get(RequestId(uuid(101))).contact_id == contact.id
        with pytest.raises(LookupError):
            uow.contacts.get(ContactId(uuid(999)))
        with pytest.raises(LookupError):
            uow.requests.get(RequestId(uuid(999)))


# Pending actions


def queue(unit_of_work: UnitOfWorkFactory, *pending: PendingAction) -> None:
    with unit_of_work() as uow:
        for p in pending:
            uow.pending_actions.add(p)
        uow.commit()


def claim(unit_of_work: UnitOfWorkFactory, now: Timestamp) -> PendingAction | None:
    with unit_of_work() as uow:
        claimed = uow.pending_actions.claim_due(now, LEASE)
        uow.commit()
    return claimed


def test_pending_action_round_trip(unit_of_work: UnitOfWorkFactory) -> None:
    store_requests(unit_of_work, alice(), 1)
    pending = PendingAction(RequestId(uuid(101)), "send-welcome", 2, at(5), 3, "smtp timeout")
    queue(unit_of_work, pending)

    assert claim(unit_of_work, at(5)) == pending


def test_claims_oldest_due_first_then_declared_order(unit_of_work: UnitOfWorkFactory) -> None:
    store_requests(unit_of_work, alice(), 1, 2)
    first, second = RequestId(uuid(101)), RequestId(uuid(102))
    queue(
        unit_of_work,
        PendingAction.queue(second, "send-welcome", 0, at(2)),
        PendingAction.queue(first, "second", 1, at(1)),
        PendingAction.queue(first, "first", 0, at(1)),
    )

    claimed = [claim(unit_of_work, at(10)) for _ in range(4)]

    assert [(c.request_id, c.action_name) if c else None for c in claimed] == [
        (first, "first"),
        (first, "second"),
        (second, "send-welcome"),
        None,
    ]


def test_action_not_due_yet_is_not_claimed(unit_of_work: UnitOfWorkFactory) -> None:
    store_requests(unit_of_work, alice(), 1)
    queue(unit_of_work, PendingAction.queue(RequestId(uuid(101)), "send-welcome", 0, at(5)))

    assert claim(unit_of_work, at(4)) is None
    assert claim(unit_of_work, at(5)) is not None


def test_claimed_action_is_free_again_after_its_lease(unit_of_work: UnitOfWorkFactory) -> None:
    store_requests(unit_of_work, alice(), 1)
    queue(unit_of_work, PendingAction.queue(RequestId(uuid(101)), "send-welcome", 0, NOW))
    assert claim(unit_of_work, NOW) is not None

    leased_until = Timestamp(NOW.value + LEASE)
    assert claim(unit_of_work, leased_until) is None
    assert claim(unit_of_work, Timestamp(leased_until.value + timedelta(seconds=1))) is not None


def test_two_workers_never_claim_the_same_action(unit_of_work: UnitOfWorkFactory) -> None:
    store_requests(unit_of_work, alice(), 1)
    queue(unit_of_work, PendingAction.queue(RequestId(uuid(101)), "send-welcome", 0, NOW))

    with unit_of_work() as first, unit_of_work() as second:
        # The first worker has not committed its claim yet: the row is still locked.
        assert first.pending_actions.claim_due(NOW, LEASE) is not None
        assert second.pending_actions.claim_due(NOW, LEASE) is None
        first.commit()

    assert claim(unit_of_work, NOW) is None


def test_reschedule_stores_the_try_and_frees_the_lease(unit_of_work: UnitOfWorkFactory) -> None:
    store_requests(unit_of_work, alice(), 1)
    queue(unit_of_work, PendingAction.queue(RequestId(uuid(101)), "send-welcome", 0, NOW))
    claimed = claim(unit_of_work, NOW)
    assert claimed is not None
    retried = claimed.record_failure("smtp timeout", NOW)
    assert retried is not None

    with unit_of_work() as uow:
        uow.pending_actions.reschedule(retried)
        uow.commit()

    assert claim(unit_of_work, retried.due_at) == retried


def test_removed_action_is_gone(engine: Engine, unit_of_work: UnitOfWorkFactory) -> None:
    store_requests(unit_of_work, alice(), 1)
    pending = PendingAction.queue(RequestId(uuid(101)), "send-welcome", 0, NOW)
    queue(unit_of_work, pending)

    with unit_of_work() as uow:
        uow.pending_actions.remove(pending)
        uow.commit()

    assert count(engine, pending_actions) == 0


def test_pending_action_needs_a_stored_request(unit_of_work: UnitOfWorkFactory) -> None:
    with pytest.raises(IntegrityError):
        queue(unit_of_work, PendingAction.queue(RequestId(uuid(999)), "send-welcome", 0, NOW))


def test_capture_then_worker_on_postgres(engine: Engine, unit_of_work: UnitOfWorkFactory) -> None:
    sources = FakeSourceCatalog([example_source(actions=(welcome_action(),))])
    clock = FixedClock()
    capture = CaptureRequest(
        sources=sources,
        unit_of_work=unit_of_work,
        clock=clock,
        ids=SequentialIds(),
        observer=FakeCaptureObserver(),
    )
    dispatcher = FakeActionDispatcher(failing={"send-welcome"})
    worker = RunPendingActions(
        sources=sources,
        unit_of_work=unit_of_work,
        clock=clock,
        actions=dispatcher,
        observer=FakeCaptureObserver(),
    )
    capture.execute(IncomingCustomerRequest("example-signup", "alice@example.com"))
    assert count(engine, pending_actions) == 1

    assert worker.run_next() is True
    assert worker.run_next() is False
    dispatcher.failing = set()
    clock.advance(timedelta(minutes=1))
    assert worker.run_next() is True

    assert count(engine, pending_actions) == 0
    with unit_of_work() as uow:
        contact = uow.contacts.get_by_email(Email("alice@example.com"))
        assert contact is not None
        success = uow.attempts.last_success(contact.id, "send-welcome")
    assert success is not None
    assert success.outcome is AttemptOutcome.SUCCEEDED


# Newsletter export


def consenting_contact(unit_of_work: UnitOfWorkFactory, n: int, *granted_days: int) -> Contact:
    """Stores contact `n` with one newsletter proof per day after NOW (none: no consent)."""
    contact = Contact.new(ContactId(uuid(n)), Email.parse(f"contact{n}@example.com"), NOW)
    requests = [
        request_for(contact, 10 * n + k, at=Timestamp(NOW.value + timedelta(days=day)))
        for k, day in enumerate(granted_days)
    ]
    for k, request in enumerate(requests):
        contact.record_newsletter_consent(proof_for(request, 10 * n + k))
    with unit_of_work() as uow:
        uow.contacts.save(contact)
        for request in requests:
            uow.requests.add(request)
        uow.commit()
    return contact


def with_newsletter_consent(
    unit_of_work: UnitOfWorkFactory, since: Timestamp | None = None
) -> list[Contact]:
    with unit_of_work() as uow:
        return list(uow.contacts.with_active_consent(ConsentPurpose.NEWSLETTER, since))


def test_contacts_with_consent_are_rebuilt_in_order_of_first_proof(
    unit_of_work: UnitOfWorkFactory,
) -> None:
    late = consenting_contact(unit_of_work, 1, 3, 5)
    consenting_contact(unit_of_work, 2)
    early = consenting_contact(unit_of_work, 3, 1)

    assert with_newsletter_consent(unit_of_work) == [early, late]


def test_since_keeps_proofs_granted_on_or_after_it(unit_of_work: UnitOfWorkFactory) -> None:
    consenting_contact(unit_of_work, 1, 1)
    on_boundary = consenting_contact(unit_of_work, 2, 2)
    since = Timestamp(NOW.value + timedelta(days=2))

    assert with_newsletter_consent(unit_of_work, since) == [on_boundary]


def test_renewal_after_since_lists_the_contact_with_all_its_proofs(
    unit_of_work: UnitOfWorkFactory,
) -> None:
    renewed = consenting_contact(unit_of_work, 1, 1, 4)
    since = Timestamp(NOW.value + timedelta(days=2))

    [listed] = with_newsletter_consent(unit_of_work, since)

    assert listed == renewed
    assert len(listed.consents[ConsentPurpose.NEWSLETTER].proofs) == 2
