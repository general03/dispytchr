from opentelemetry.trace import Status, StatusCode, TracerProvider

from dispytchr.adapters.outbound.telemetry.names import SCOPE
from dispytchr.application.ports.outbound.email_sender import (
    EmailNotSent,
    EmailSender,
    OutgoingEmail,
)


class InstrumentedEmailSender:
    """Wraps an `EmailSender` in a span `email send`, without any address."""

    def __init__(self, sender: EmailSender, tracer_provider: TracerProvider) -> None:
        self._sender = sender
        self._tracer = tracer_provider.get_tracer(SCOPE)

    def send(self, email: OutgoingEmail) -> None:
        with self._tracer.start_as_current_span(
            "email send", record_exception=False, set_status_on_exception=False
        ) as span:
            try:
                self._sender.send(email)
            except EmailNotSent as error:
                span.set_status(Status(StatusCode.ERROR, str(error)))
                raise
