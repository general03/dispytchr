from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from typing import Protocol

from dispytchr.domain.model.email import Email
from dispytchr.domain.model.timestamp import Timestamp


@dataclass(frozen=True, slots=True)
class ExportPeriod:
    """Which consents an export keeps: since a day (UTC), the last days, or all of them."""

    since_day: date | None = None
    last_days: int | None = None

    def __post_init__(self) -> None:
        if self.since_day is not None and self.last_days is not None:
            raise ValueError("give either a day or a number of days, not both")
        if self.last_days is not None and self.last_days < 1:
            raise ValueError("the number of days must be at least 1")

    def start(self, now: Timestamp) -> Timestamp | None:
        if self.since_day is not None:
            return Timestamp(datetime.combine(self.since_day, time(), tzinfo=UTC))
        if self.last_days is not None:
            return Timestamp(now.value - timedelta(days=self.last_days))
        return None

    def describe(self) -> str:
        if self.since_day is not None:
            return f"since {self.since_day.isoformat()}"
        if self.last_days == 1:
            return "last day"
        if self.last_days is not None:
            return f"last {self.last_days} days"
        return "all consents"


@dataclass(frozen=True, slots=True)
class ExportFile:
    filename: str
    content: bytes
    count: int
    """Number of contacts listed."""


class ExportNewsletterContactsPort(Protocol):
    def execute(self, period: ExportPeriod, send_to: Email | None = None) -> ExportFile:
        """The CSV of the contacts whose newsletter consent falls in `period`. Reads only.

        With `send_to`, the file is also emailed to that address. Raises `EmailNotSent` if
        the SMTP server does not accept it.
        """
        ...
