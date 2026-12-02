from typing import Protocol

from dispytchr.domain.model.action_attempt import ActionAttempt
from dispytchr.domain.model.customer_request import CustomerRequest
from dispytchr.domain.model.identifiers import SourceId
from dispytchr.domain.model.pending_action import PendingAction


class CaptureObserver(Protocol):
    """Told about what a capture did, so whoever runs dispytchr can see it operate."""

    def request_captured(self, request: CustomerRequest) -> None:
        """Called once the request is stored."""
        ...

    def action_attempted(self, source_id: SourceId, attempt: ActionAttempt) -> None:
        """Called once the action is finished and its attempt stored, whatever its outcome."""
        ...

    def action_try_failed(self, source_id: SourceId, pending: PendingAction) -> None:
        """Called once a failed try is stored and the action rescheduled."""
        ...
