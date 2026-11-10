from dataclasses import dataclass
from datetime import datetime

from dispytchr.domain.errors import InvalidTimestamp


@dataclass(frozen=True, slots=True, order=True)
class Timestamp:
    """A moment in time, always timezone-aware."""

    value: datetime

    def __post_init__(self) -> None:
        if self.value.tzinfo is None:
            raise InvalidTimestamp(f"timestamp must be timezone-aware, got {self.value!r}")

    def __str__(self) -> str:
        return self.value.isoformat()
