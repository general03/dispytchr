from typing import Protocol

from dispytchr.domain.model.timestamp import Timestamp


class Clock(Protocol):
    def now(self) -> Timestamp:
        """Current time, in UTC."""
        ...
