from dataclasses import dataclass, replace
from datetime import timedelta
from typing import Self

from dispytchr.domain.errors import InvalidAction
from dispytchr.domain.model.identifiers import RequestId
from dispytchr.domain.model.timestamp import Timestamp


@dataclass(frozen=True, slots=True)
class RetryPolicy:
    """How many times a failed action is tried, and how long to wait between two tries."""

    max_tries: int
    first_delay: timedelta
    max_delay: timedelta

    def __post_init__(self) -> None:
        if self.max_tries < 1:
            raise InvalidAction("an action must be tried at least once")
        if not timedelta(0) < self.first_delay <= self.max_delay:
            raise InvalidAction("retry delays must be positive, the first one at most the last")

    def delay_after(self, failed_tries: int) -> timedelta:
        """Wait after the `failed_tries`-th failure: doubles each time, up to `max_delay`."""
        delay = self.first_delay
        for _ in range(failed_tries - 1):
            delay = min(delay * 2, self.max_delay)
        return delay


RETRY_POLICY = RetryPolicy(
    max_tries=5, first_delay=timedelta(minutes=1), max_delay=timedelta(hours=1)
)


@dataclass(frozen=True, slots=True)
class PendingAction:
    """An action of a request, queued with the capture and waiting for the worker.

    Holds no address and no message body: the worker reads them when it runs the action.
    """

    request_id: RequestId
    action_name: str
    position: int
    """Rank of the action in its source's declaration, so first tries keep that order."""
    due_at: Timestamp
    tries: int = 0
    last_error: str | None = None

    def __post_init__(self) -> None:
        if not self.action_name:
            raise InvalidAction("pending action needs an action name")
        if self.position < 0 or self.tries < 0:
            raise InvalidAction(f"pending action {self.action_name}: negative position or tries")
        if (self.tries > 0) != (self.last_error is not None):
            raise InvalidAction(
                f"pending action {self.action_name}: an error summary goes with each failed try"
            )

    @classmethod
    def queue(cls, request_id: RequestId, action_name: str, position: int, now: Timestamp) -> Self:
        return cls(request_id, action_name, position, due_at=now)

    def record_failure(
        self, error_summary: str, now: Timestamp, policy: RetryPolicy = RETRY_POLICY
    ) -> Self | None:
        """The action rescheduled after this failed try, or None if it was the last try."""
        tries = self.tries + 1
        if tries >= policy.max_tries:
            return None
        due_at = Timestamp(now.value + policy.delay_after(tries))
        return replace(self, tries=tries, due_at=due_at, last_error=error_summary)
