from dataclasses import dataclass
from typing import Protocol

from dispytchr.domain.model.email import Email


@dataclass(frozen=True, slots=True)
class Attachment:
    filename: str
    media_type: str
    """A bare `type/subtype`, such as `text/csv`."""
    content: bytes


@dataclass(frozen=True, slots=True)
class OutgoingEmail:
    to: Email
    subject: str
    text_body: str
    html_body: str
    attachments: tuple[Attachment, ...] = ()


class EmailNotSent(Exception):
    """The message was not accepted for delivery.

    The message is a short summary that is safe to store, such as `smtp timeout`.
    """


class EmailSender(Protocol):
    def send(self, email: OutgoingEmail) -> None:
        """Hand the message over for delivery, from the configured sender address.

        Raises `EmailNotSent` if it is not accepted.
        """
        ...
