from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import Self

from dispytchr.domain.model.identifiers import ContactId, RequestId, SourceId
from dispytchr.domain.model.timestamp import Timestamp

type JsonValue = str | int | float | bool | list[JsonValue] | dict[str, JsonValue] | None
type Payload = Mapping[str, JsonValue]


@dataclass(frozen=True, slots=True)
class CustomerRequest:
    """One submission received from a source. An immutable fact."""

    id: RequestId
    contact_id: ContactId
    source_id: SourceId
    received_at: Timestamp
    payload: Payload

    def __post_init__(self) -> None:
        object.__setattr__(self, "payload", MappingProxyType(dict(self.payload)))

    @classmethod
    def receive(
        cls,
        id: RequestId,
        contact_id: ContactId,
        source_id: SourceId,
        received_at: Timestamp,
        payload: Payload,
    ) -> Self:
        return cls(
            id=id,
            contact_id=contact_id,
            source_id=source_id,
            received_at=received_at,
            payload=payload,
        )
