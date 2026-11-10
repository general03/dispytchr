from dataclasses import dataclass

from dispytchr.application.ports.inbound.capture_request import CaptureRequestPort


@dataclass(frozen=True, slots=True)
class UseCases:
    capture_request: CaptureRequestPort
