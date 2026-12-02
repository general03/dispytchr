from dataclasses import dataclass

from dispytchr.application.ports.inbound.capture_request import CaptureRequestPort
from dispytchr.application.ports.inbound.newsletter_export import ExportNewsletterContactsPort
from dispytchr.application.ports.inbound.run_pending_actions import RunPendingActionsPort


@dataclass(frozen=True, slots=True)
class UseCases:
    capture_request: CaptureRequestPort
    run_pending_actions: RunPendingActionsPort
    export_newsletter_contacts: ExportNewsletterContactsPort
