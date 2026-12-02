import dataclasses
import logging
import smtplib
import socket
from collections.abc import Iterator

import pytest

from dispytchr.adapters.outbound.email.smtp_sender import SmtpEmailSender, SmtpSecurity
from dispytchr.application.ports.outbound.email_sender import (
    Attachment,
    EmailNotSent,
    EmailSender,
    OutgoingEmail,
)
from dispytchr.domain.model.email import Email
from tests.integration.adapters.email.conftest import Mailpit

pytestmark = pytest.mark.integration

SENDER = "Example <hello@sender.example>"
EMAIL = OutgoingEmail(
    to=Email("alice@example.com"),
    subject="Your guide « Python »",
    text_body="Get it here: https://files.example/guide.pdf\n",
    html_body='<p><a href="https://files.example/guide.pdf">Download</a></p>\n',
)


def plain_sender(host: str, port: int, timeout: float = 5) -> SmtpEmailSender:
    return SmtpEmailSender(
        host=host, port=port, sender=SENDER, security=SmtpSecurity.NONE, timeout=timeout
    )


@pytest.fixture
def closed_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port: int = probe.getsockname()[1]
    return port


@pytest.fixture
def silent_server() -> Iterator[int]:
    """Accepts TCP connections but never sends the SMTP greeting."""
    with socket.socket() as server:
        server.bind(("127.0.0.1", 0))
        server.listen(1)
        yield server.getsockname()[1]


def test_message_is_delivered_with_both_parts_and_no_attachment(mailpit: Mailpit) -> None:
    sender: EmailSender = plain_sender(mailpit.host, mailpit.smtp_port)

    sender.send(EMAIL)

    [message] = mailpit.messages()
    assert message["Subject"] == "Your guide « Python »"
    assert message["From"] == {"Name": "Example", "Address": "hello@sender.example"}
    assert message["To"] == [{"Name": "", "Address": "alice@example.com"}]
    assert "https://files.example/guide.pdf" in str(message["Text"])
    assert 'href="https://files.example/guide.pdf"' in str(message["HTML"])
    assert message["Attachments"] == []
    assert str(message["MessageID"]).endswith("@sender.example")


def test_attachment_arrives_with_its_filename_and_content(mailpit: Mailpit) -> None:
    csv = b"email\r\nbob@example.com\r\n"
    email = dataclasses.replace(EMAIL, attachments=(Attachment("export.csv", "text/csv", csv),))

    plain_sender(mailpit.host, mailpit.smtp_port).send(email)

    [message] = mailpit.messages()
    attachments = message["Attachments"]
    assert isinstance(attachments, list)
    [attachment] = attachments
    assert attachment["FileName"] == "export.csv"
    assert attachment["ContentType"] == "text/csv"
    part = mailpit.api.get(f"/api/v1/message/{message['ID']}/part/{attachment['PartID']}")
    assert part.content == csv
    assert "https://files.example/guide.pdf" in str(message["Text"])


def test_accepted_email_is_logged_without_recipient(
    mailpit: Mailpit, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO, logger="dispytchr")

    plain_sender(mailpit.host, mailpit.smtp_port).send(EMAIL)

    [record] = [r for r in caplog.records if r.getMessage() == "email accepted"]
    assert vars(record)["smtp_server"] == f"{mailpit.host}:{mailpit.smtp_port}"
    assert "alice@example.com" not in str(vars(record))


def test_refused_email_is_not_logged_as_accepted(
    closed_port: int, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO, logger="dispytchr")

    with pytest.raises(EmailNotSent):
        plain_sender("127.0.0.1", closed_port).send(EMAIL)

    assert not [r for r in caplog.records if r.getMessage() == "email accepted"]


def test_sender_logs_in_when_a_username_is_set(mailpit: Mailpit) -> None:
    sender = SmtpEmailSender(
        host=mailpit.host,
        port=mailpit.smtp_port,
        sender=SENDER,
        security=SmtpSecurity.NONE,
        timeout=5,
        username="dispytchr",
        password="secret",
    )

    sender.send(EMAIL)

    assert len(mailpit.messages()) == 1


@pytest.mark.parametrize(
    "address",
    [
        "x<victim@other.org>",
        "a,victim@other.org",
        "foo(1)victim@other.org",
        "(x)victim@other.org",
        "victim(1)@other.org",
        "(a@b.example",
        ":a@b.example",
        'a@"b".example',
    ],
)
def test_address_a_header_would_read_differently_is_refused(mailpit: Mailpit, address: str) -> None:
    hostile = dataclasses.replace(EMAIL, to=Email(address))

    with pytest.raises(EmailNotSent, match=r"^smtp invalid recipient$"):
        plain_sender(mailpit.host, mailpit.smtp_port).send(hostile)

    assert mailpit.messages() == []


def test_failed_goodbye_after_delivery_is_not_a_failure(
    mailpit: Mailpit, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refuse_quit(self: smtplib.SMTP) -> None:
        self.close()
        raise smtplib.SMTPResponseException(421, b"closing")

    monkeypatch.setattr(smtplib.SMTP, "quit", refuse_quit)

    plain_sender(mailpit.host, mailpit.smtp_port).send(EMAIL)

    assert len(mailpit.messages()) == 1


def test_refused_recipient_is_summarized(mailpit: Mailpit) -> None:
    refused = dataclasses.replace(EMAIL, to=Email("alice@refused.example"))

    with pytest.raises(EmailNotSent, match=r"^smtp recipient refused$"):
        plain_sender(mailpit.host, mailpit.smtp_port).send(refused)

    assert mailpit.messages() == []


def test_refused_connection_is_summarized(closed_port: int) -> None:
    with pytest.raises(EmailNotSent, match=r"^smtp connection refused$"):
        plain_sender("127.0.0.1", closed_port).send(EMAIL)


def test_slow_server_is_abandoned_after_the_timeout(silent_server: int) -> None:
    with pytest.raises(EmailNotSent, match=r"^smtp timeout$"):
        plain_sender("127.0.0.1", silent_server, timeout=0.3).send(EMAIL)


@pytest.mark.parametrize("security", [SmtpSecurity.STARTTLS, SmtpSecurity.SSL])
def test_tls_against_a_plain_server_fails_with_a_summary(
    mailpit: Mailpit, security: SmtpSecurity
) -> None:
    sender = SmtpEmailSender(
        host=mailpit.host, port=mailpit.smtp_port, sender=SENDER, security=security, timeout=5
    )

    with pytest.raises(EmailNotSent) as raised:
        sender.send(EMAIL)

    assert str(raised.value).startswith("smtp ")
    assert "alice@example.com" not in str(raised.value)
    assert mailpit.messages() == []
