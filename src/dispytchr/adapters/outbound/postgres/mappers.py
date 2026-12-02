"""Conversions between table rows and domain objects, in both directions."""

from collections.abc import Iterable, Mapping
from typing import Any

from dispytchr.domain.model.action_attempt import ActionAttempt, AttemptOutcome
from dispytchr.domain.model.contact import Consent, ConsentProof, ConsentPurpose, Contact
from dispytchr.domain.model.customer_request import CustomerRequest
from dispytchr.domain.model.email import Email
from dispytchr.domain.model.identifiers import ConsentId, ContactId, RequestId, SourceId
from dispytchr.domain.model.pending_action import PendingAction
from dispytchr.domain.model.timestamp import Timestamp

type Row = Mapping[Any, Any]
"""A table row as returned by `.mappings()`: column name to value."""


def contact_to_row(contact: Contact) -> dict[str, Any]:
    return {
        "id": contact.id.value,
        "email": contact.email.value,
        "first_seen_at": contact.first_seen_at.value,
    }


def consent_rows(contact: Contact) -> list[dict[str, Any]]:
    """One `consents` row per proof of the contact."""
    return [
        {
            "id": proof.id.value,
            "contact_id": contact.id.value,
            "purpose": consent.purpose.value,
            "granted_at": proof.granted_at.value,
            "source_id": proof.source_id.value,
            "request_id": proof.request_id.value,
            "wording_version": proof.wording_version,
        }
        for consent in contact.consents.values()
        for proof in consent.proofs
    ]


def contact_from_rows(row: Row, consent_rows: Iterable[Row]) -> Contact:
    """Rebuild a contact from its row and its `consents` rows, oldest proof first."""
    consents: dict[ConsentPurpose, Consent] = {}
    for consent_row in consent_rows:
        purpose = ConsentPurpose(consent_row["purpose"])
        proof = _proof_from_row(consent_row)
        if purpose in consents:
            consents[purpose].proofs.append(proof)
        else:
            consents[purpose] = Consent(purpose=purpose, proofs=[proof])
    return Contact(
        id=ContactId(row["id"]),
        email=Email(row["email"]),
        first_seen_at=Timestamp(row["first_seen_at"]),
        consents=consents,
    )


def request_to_row(request: CustomerRequest) -> dict[str, Any]:
    return {
        "id": request.id.value,
        "contact_id": request.contact_id.value,
        "source_id": request.source_id.value,
        "received_at": request.received_at.value,
        "payload": dict(request.payload),
    }


def request_from_row(row: Row) -> CustomerRequest:
    return CustomerRequest(
        id=RequestId(row["id"]),
        contact_id=ContactId(row["contact_id"]),
        source_id=SourceId(row["source_id"]),
        received_at=Timestamp(row["received_at"]),
        payload=row["payload"],
    )


def attempt_to_row(attempt: ActionAttempt) -> dict[str, Any]:
    return {
        "request_id": attempt.request_id.value,
        "action_name": attempt.action_name,
        "attempted_at": attempt.attempted_at.value,
        "outcome": attempt.outcome.value,
        "error_summary": attempt.error_summary,
    }


def attempt_from_row(row: Row) -> ActionAttempt:
    return ActionAttempt(
        request_id=RequestId(row["request_id"]),
        action_name=row["action_name"],
        attempted_at=Timestamp(row["attempted_at"]),
        outcome=AttemptOutcome(row["outcome"]),
        error_summary=row["error_summary"],
    )


def pending_to_row(pending: PendingAction) -> dict[str, Any]:
    return {
        "request_id": pending.request_id.value,
        "action_name": pending.action_name,
        "position": pending.position,
        "tries": pending.tries,
        "due_at": pending.due_at.value,
        "last_error": pending.last_error,
    }


def pending_from_row(row: Row) -> PendingAction:
    return PendingAction(
        request_id=RequestId(row["request_id"]),
        action_name=row["action_name"],
        position=row["position"],
        due_at=Timestamp(row["due_at"]),
        tries=row["tries"],
        last_error=row["last_error"],
    )


def _proof_from_row(row: Row) -> ConsentProof:
    return ConsentProof(
        id=ConsentId(row["id"]),
        granted_at=Timestamp(row["granted_at"]),
        source_id=SourceId(row["source_id"]),
        request_id=RequestId(row["request_id"]),
        wording_version=row["wording_version"],
    )
