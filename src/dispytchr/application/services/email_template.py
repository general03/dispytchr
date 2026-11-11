import html
from collections.abc import Mapping
from dataclasses import dataclass
from string import Template

from dispytchr.application.ports.outbound.email_sender import OutgoingEmail
from dispytchr.domain.model.email import Email


@dataclass(frozen=True, slots=True)
class EmailTemplate:
    """Subject and bodies of an email, with `$name` placeholders filled from parameters."""

    subject: str
    text_body: str
    html_body: str

    @property
    def placeholders(self) -> frozenset[str]:
        parts = (self.subject, self.text_body, self.html_body)
        return frozenset(name for part in parts for name in Template(part).get_identifiers())

    def render(self, to: Email, parameters: Mapping[str, str]) -> OutgoingEmail:
        """Raises `KeyError` if a placeholder has no parameter."""
        escaped = {name: html.escape(value) for name, value in parameters.items()}
        return OutgoingEmail(
            to=to,
            subject=Template(self.subject).substitute(parameters),
            text_body=Template(self.text_body).substitute(parameters),
            html_body=Template(self.html_body).substitute(escaped),
        )
