from datetime import UTC, datetime, timedelta
from uuid import UUID

import pytest

from dispytchr.adapters.outbound.postgres.mappers import (
    attempt_from_row,
    attempt_to_row,
    consent_rows,
    contact_from_rows,
    contact_to_row,
    request_from_row,
    request_to_row,
)
from dispytchr.domain.model.action_attempt import ActionAttempt
from dispytchr.domain.model.contact import ConsentProof, ConsentPurpose, Contact
from dispytchr.domain.model.customer_request import CustomerRequest
from dispytchr.domain.model.email import Email
from dispytchr.domain.model.identifiers import ConsentId, ContactId, RequestId, SourceId
from dispytchr.domain.model.timestamp import Timestamp

NOW = Timestamp(datetime(2026, 11, 9, 12, 0, tzinfo=UTC))
SOURCE = SourceId("example-signup")


def proof(n: int, at: Timestamp = NOW) -> ConsentProof:
    return ConsentProof(
        id=ConsentId(UUID(int=200 + n)),
        granted_at=at,
        source_id=SOURCE,
        request_id=RequestId(UUID(int=100 + n)),
        wording_version="2026-11-v1",
    )


def test_contact_with_consent_round_trips() -> None:
    contact = Contact.new(ContactId(UUID(int=1)), Email.parse("alice@example.com"), NOW)
    contact.record_newsletter_consent(proof(1))
    contact.record_newsletter_consent(proof(2, at=Timestamp(NOW.value + timedelta(days=1))))

    rebuilt = contact_from_rows(contact_to_row(contact), consent_rows(contact))

    assert rebuilt == contact
    assert len(rebuilt.consents[ConsentPurpose.NEWSLETTER].proofs) == 2


def test_contact_without_consent_has_no_consent_rows() -> None:
    contact = Contact.new(ContactId(UUID(int=1)), Email.parse("alice@example.com"), NOW)

    assert consent_rows(contact) == []
    assert contact_from_rows(contact_to_row(contact), []) == contact


def test_request_round_trips() -> None:
    request = CustomerRequest.receive(
        id=RequestId(UUID(int=101)),
        contact_id=ContactId(UUID(int=1)),
        source_id=SOURCE,
        received_at=NOW,
        payload={"email": "Alice@example.com", "newsletter_consent": True},
    )

    row = request_to_row(request)

    assert row["payload"] == {"email": "Alice@example.com", "newsletter_consent": True}
    assert request_from_row(row) == request


@pytest.mark.parametrize(
    "attempt",
    [
        ActionAttempt.succeeded(RequestId(UUID(int=100)), "send-welcome", NOW),
        ActionAttempt.failed(RequestId(UUID(int=100)), "send-welcome", NOW, "smtp timeout"),
        ActionAttempt.skipped(RequestId(UUID(int=100)), "send-welcome", NOW),
    ],
    ids=["succeeded", "failed", "skipped"],
)
def test_attempt_round_trips(attempt: ActionAttempt) -> None:
    row = attempt_to_row(attempt)

    assert set(row) == {"request_id", "action_name", "attempted_at", "outcome", "error_summary"}
    assert attempt_from_row(row) == attempt
