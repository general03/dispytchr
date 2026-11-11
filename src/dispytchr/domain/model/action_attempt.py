from dataclasses import dataclass
from datetime import timedelta
from enum import StrEnum
from typing import Self

from dispytchr.domain.errors import InvalidAction
from dispytchr.domain.model.identifiers import RequestId
from dispytchr.domain.model.timestamp import Timestamp


class AttemptOutcome(StrEnum):
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    SKIPPED = "skipped"
    """Not run because the contact received this action within its cooldown."""


@dataclass(frozen=True, slots=True)
class ActionAttempt:
    """One run (or skip) of an action for a request. Holds no address and no message body."""

    request_id: RequestId
    action_name: str
    attempted_at: Timestamp
    outcome: AttemptOutcome
    error_summary: str | None = None

    def __post_init__(self) -> None:
        failed = self.outcome is AttemptOutcome.FAILED
        if failed and not self.error_summary:
            raise InvalidAction(f"failed attempt of {self.action_name} needs an error summary")
        if not failed and self.error_summary is not None:
            raise InvalidAction(f"only a failed attempt has an error summary, not {self.outcome}")

    @classmethod
    def succeeded(cls, request_id: RequestId, action_name: str, at: Timestamp) -> Self:
        return cls(request_id, action_name, at, AttemptOutcome.SUCCEEDED)

    @classmethod
    def failed(
        cls, request_id: RequestId, action_name: str, at: Timestamp, error_summary: str
    ) -> Self:
        return cls(request_id, action_name, at, AttemptOutcome.FAILED, error_summary)

    @classmethod
    def skipped(cls, request_id: RequestId, action_name: str, at: Timestamp) -> Self:
        return cls(request_id, action_name, at, AttemptOutcome.SKIPPED)

    def is_within_cooldown(self, cooldown: timedelta, now: Timestamp) -> bool:
        """True if this attempt stops the same action from running again at `now`.

        Only a success starts a cooldown, so a visitor can retry after a failure.
        """
        return (
            self.outcome is AttemptOutcome.SUCCEEDED
            and now.value - self.attempted_at.value < cooldown
        )
