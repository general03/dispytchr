from typing import Protocol

from dispytchr.domain.model.action_attempt import ActionAttempt
from dispytchr.domain.model.customer_request import CustomerRequest
from dispytchr.domain.model.identifiers import SourceId


class CaptureObserver(Protocol):
    """Told about what a capture did, so whoever runs dispytchr can see it operate."""

    def request_captured(self, request: CustomerRequest) -> None:
        """Called once the request is stored."""
        ...

    def action_attempted(self, source_id: SourceId, attempt: ActionAttempt) -> None:
        """Called once the attempt is stored, whatever its outcome."""
        ...
