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


class CaptureRequestPort(Protocol):
    def execute(self, incoming: IncomingCustomerRequest) -> CaptureResult:
        """Store the request, its contact and consent, and queue the source's actions.

        Raises `UnknownSource` or `InvalidEmail`; nothing is stored in that case.
        """
        ...
