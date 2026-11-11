import smtplib
import ssl

import pytest

from dispytchr.adapters.outbound.email.smtp_sender import SmtpEmailSender


def disconnected_by_timeout() -> smtplib.SMTPServerDisconnected:
    """What smtplib raises when the server does not answer within the timeout."""
    error = smtplib.SMTPServerDisconnected("Connection unexpectedly closed: timed out")
    error.__context__ = TimeoutError("timed out")
    return error


@pytest.mark.parametrize(
    ("error", "summary"),
    [
        (TimeoutError("timed out"), "smtp timeout"),
        (disconnected_by_timeout(), "smtp timeout"),
        (ConnectionRefusedError(111, "refused"), "smtp connection refused"),
        (smtplib.SMTPAuthenticationError(535, b"bad credentials"), "smtp authentication failed"),
        (
            smtplib.SMTPRecipientsRefused({"alice@example.com": (550, b"no such user")}),
            "smtp recipient refused",
        ),
        (smtplib.SMTPSenderRefused(553, b"no", "hello@sender.example"), "smtp sender refused"),
        (smtplib.SMTPDataError(554, b"spam detected for alice@example.com"), "smtp error 554"),
        (smtplib.SMTPServerDisconnected("gone"), "smtp server disconnected"),
        (ssl.SSLError("bad handshake"), "smtp tls error"),
        (smtplib.SMTPNotSupportedError("no STARTTLS"), "smtp error"),
        (OSError("network unreachable"), "smtp connection error"),
        (UnicodeEncodeError("ascii", "é", 0, 1, "no"), "smtp invalid message"),
    ],
)
def test_error_summary_is_short_and_holds_no_address(
    error: OSError | ValueError, summary: str
) -> None:
    assert SmtpEmailSender.error_summary(error) == summary
