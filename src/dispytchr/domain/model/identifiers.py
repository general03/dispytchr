import re
from dataclasses import dataclass
from uuid import UUID

from dispytchr.domain.errors import InvalidIdentifier

_SOURCE_ID_PATTERN = re.compile(r"[a-z0-9-]+")


@dataclass(frozen=True, slots=True)
class ContactId:
    value: UUID

    def __str__(self) -> str:
        return str(self.value)


@dataclass(frozen=True, slots=True)
class RequestId:
    value: UUID

    def __str__(self) -> str:
        return str(self.value)


@dataclass(frozen=True, slots=True)
class ConsentId:
    value: UUID

    def __str__(self) -> str:
        return str(self.value)


@dataclass(frozen=True, slots=True)
class SourceId:
    """Identifier of a request source: lowercase letters, digits and hyphens."""

    value: str

    def __post_init__(self) -> None:
        if not _SOURCE_ID_PATTERN.fullmatch(self.value):
            raise InvalidIdentifier(
                f"invalid source identifier {self.value!r}: "
                "expected lowercase letters, digits and hyphens"
            )

    def __str__(self) -> str:
        return self.value
