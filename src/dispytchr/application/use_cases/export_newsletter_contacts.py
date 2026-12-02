from html import escape

from dispytchr.application.ports.inbound.newsletter_export import ExportFile, ExportPeriod
from dispytchr.application.ports.outbound.clock import Clock
from dispytchr.application.ports.outbound.email_sender import (
    Attachment,
    EmailSender,
    OutgoingEmail,
)
from dispytchr.application.ports.outbound.storage import UnitOfWorkFactory
from dispytchr.application.services.newsletter_export_file import NewsletterExportFile
from dispytchr.domain.model.contact import ConsentPurpose
from dispytchr.domain.model.email import Email

CSV_MEDIA_TYPE = "text/csv"


class ExportNewsletterContacts:
    """Lists the contacts with a newsletter consent in a period, as a CSV file. Reads only.

    With a recipient, the file is also emailed as an attachment, even when it lists nobody:
    a scheduled run then always reports that it ran.
    """

    def __init__(self, unit_of_work: UnitOfWorkFactory, clock: Clock, sender: EmailSender) -> None:
        self._unit_of_work = unit_of_work
        self._clock = clock
        self._sender = sender

    def execute(self, period: ExportPeriod, send_to: Email | None = None) -> ExportFile:
        now = self._clock.now()
        with self._unit_of_work() as uow:
            contacts = uow.contacts.with_active_consent(
                ConsentPurpose.NEWSLETTER, period.start(now)
            )
        file = NewsletterExportFile.build([c.email for c in contacts], now.value.date())
        if send_to is not None:
            self._send(file, period, send_to)
        return file

    def _send(self, file: ExportFile, period: ExportPeriod, recipient: Email) -> None:
        summary = f"{self._contacts(file.count)} with newsletter consent, {period.describe()}"
        advice = "Import the attached file in your newsletter platform, then delete it."
        self._sender.send(
            OutgoingEmail(
                to=recipient,
                subject=f"Newsletter export: {summary}",
                text_body=f"{summary}.\n\n{advice}\n",
                html_body=f"<p>{escape(summary)}.</p><p>{escape(advice)}</p>",
                attachments=(Attachment(file.filename, CSV_MEDIA_TYPE, file.content),),
            )
        )

    @staticmethod
    def _contacts(count: int) -> str:
        return "1 contact" if count == 1 else f"{count} contacts"
