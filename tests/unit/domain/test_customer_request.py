import dataclasses
from datetime import UTC, datetime
from uuid import UUID

import pytest

from dispytchr.domain.model.customer_request import CustomerRequest
from dispytchr.domain.model.identifiers import ContactId, RequestId, SourceId
from dispytchr.domain.model.timestamp import Timestamp

NOW = Timestamp(datetime(2026, 11, 9, 12, 0, tzinfo=UTC))


def receive(payload: dict[str, object] | None = None) -> CustomerRequest:
    return CustomerRequest.receive(
        id=RequestId(UUID(int=1)),
        contact_id=ContactId(UUID(int=2)),
        source_id=SourceId("example-signup"),
        received_at=NOW,
        payload=payload or {"email": "alice@example.com", "newsletter_consent": True},  # type: ignore[arg-type]
    )


def test_receive_builds_the_request() -> None:
    request = receive()

    assert request.id == RequestId(UUID(int=1))
    assert request.contact_id == ContactId(UUID(int=2))
    assert request.source_id == SourceId("example-signup")
    assert request.received_at == NOW
    assert dict(request.payload) == {"email": "alice@example.com", "newsletter_consent": True}


def test_request_is_immutable() -> None:
    request = receive()

    with pytest.raises(dataclasses.FrozenInstanceError):
        request.received_at = NOW  # type: ignore[misc]
    with pytest.raises(TypeError):
        request.payload["email"] = "mallory@example.com"  # type: ignore[index]


def test_payload_is_copied() -> None:
    payload: dict[str, object] = {"email": "alice@example.com"}
    request = receive(payload)

    payload["email"] = "mallory@example.com"

    assert request.payload["email"] == "alice@example.com"
