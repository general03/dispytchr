from datetime import UTC, datetime, timedelta
from uuid import UUID

import pytest

from dispytchr.domain.errors import InvalidConsent
from dispytchr.domain.model.contact import Consent, ConsentProof, ConsentPurpose, Contact
from dispytchr.domain.model.email import Email
from dispytchr.domain.model.identifiers import ConsentId, ContactId, RequestId, SourceId
from dispytchr.domain.model.timestamp import Timestamp

NOW = Timestamp(datetime(2026, 11, 9, 12, 0, tzinfo=UTC))
SOURCE = SourceId("example-signup")


def uuid(n: int) -> UUID:
    return UUID(int=n)


def new_contact() -> Contact:
    return Contact.new(ContactId(uuid(1)), Email.parse("alice@example.com"), NOW)


def proof(n: int, at: Timestamp = NOW, source: SourceId = SOURCE) -> ConsentProof:
    return ConsentProof(
        id=ConsentId(uuid(100 + n)),
        granted_at=at,
        source_id=source,
        request_id=RequestId(uuid(200 + n)),
        wording_version="2026-11-v1",
    )


def test_new_contact_has_no_consent() -> None:
    contact = new_contact()

    assert contact.email == Email("alice@example.com")
    assert contact.first_seen_at == NOW
    assert contact.active_consent(ConsentPurpose.NEWSLETTER) is None


def test_first_newsletter_consent_is_recorded_with_its_proof() -> None:
    contact = new_contact()

    contact.record_newsletter_consent(proof(1))

    consent = contact.active_consent(ConsentPurpose.NEWSLETTER)
    assert consent is not None
    assert consent.purpose is ConsentPurpose.NEWSLETTER
    assert consent.proofs == [proof(1)]
    assert consent.granted_at == NOW


def test_renewed_consent_keeps_one_active_consent_and_appends_the_proof() -> None:
    contact = new_contact()
    later = Timestamp(NOW.value + timedelta(days=3))

    contact.record_newsletter_consent(proof(1))
    contact.record_newsletter_consent(proof(2, at=later))

    assert list(contact.consents) == [ConsentPurpose.NEWSLETTER]
    consent = contact.consents[ConsentPurpose.NEWSLETTER]
    assert consent.proofs == [proof(1), proof(2, at=later)]
    assert consent.granted_at == NOW


def test_consent_is_granted_from_the_source_of_its_first_proof() -> None:
    contact = new_contact()
    backend = SourceId("example-backend")

    contact.record_newsletter_consent(proof(1))
    contact.record_newsletter_consent(proof(2, source=backend))

    assert contact.consents[ConsentPurpose.NEWSLETTER].granted_from == SOURCE


def test_recording_the_same_proof_twice_is_idempotent() -> None:
    contact = new_contact()

    contact.record_newsletter_consent(proof(1))
    contact.record_newsletter_consent(proof(1))

    assert contact.consents[ConsentPurpose.NEWSLETTER].proofs == [proof(1)]


def test_proof_needs_a_wording_version() -> None:
    with pytest.raises(InvalidConsent, match="wording version"):
        ConsentProof(ConsentId(uuid(1)), NOW, SOURCE, RequestId(uuid(2)), "")


def test_consent_needs_a_proof() -> None:
    with pytest.raises(InvalidConsent, match="at least one proof"):
        Consent(purpose=ConsentPurpose.NEWSLETTER, proofs=[])


def test_consented_through_the_request_that_granted_the_consent() -> None:
    contact = new_contact()
    contact.record_newsletter_consent(proof(1))

    assert contact.consented_through(ConsentPurpose.NEWSLETTER, proof(1).request_id)


def test_not_consented_through_a_request_that_gave_no_proof() -> None:
    contact = new_contact()
    contact.record_newsletter_consent(proof(1))

    assert not contact.consented_through(ConsentPurpose.NEWSLETTER, proof(2).request_id)


def test_consented_through_the_request_that_renewed_the_consent() -> None:
    contact = new_contact()
    contact.record_newsletter_consent(proof(1))
    contact.record_newsletter_consent(proof(2, at=Timestamp(NOW.value + timedelta(days=1))))

    assert contact.consented_through(ConsentPurpose.NEWSLETTER, proof(2).request_id)


def test_not_consented_through_any_request_without_consent() -> None:
    assert not new_contact().consented_through(ConsentPurpose.NEWSLETTER, proof(1).request_id)
