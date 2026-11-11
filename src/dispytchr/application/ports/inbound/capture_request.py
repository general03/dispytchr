from dataclasses import dataclass
from typing import Protocol

from dispytchr.domain.model.identifiers import RequestId


@dataclass(frozen=True, slots=True)
class IncomingCustomerRequest:
    source_id: str
    email: str
    newsletter_consent: bool = False


@dataclass(frozen=True, slots=True)
class CaptureResult:
    request_id: RequestId
    any_failed: bool
    """True if at least one action of the source failed. The capture is stored anyway."""


class CaptureRequestPort(Protocol):
    def execute(self, incoming: IncomingCustomerRequest) -> CaptureResult:
        """Store the request, its contact and consent, then run the source's actions.

        Raises `UnknownSource` or `InvalidEmail`; nothing is stored in that case.
        """
        ...
