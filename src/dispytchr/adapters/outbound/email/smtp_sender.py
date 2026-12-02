import logging
import smtplib
import ssl
from email.errors import MessageError
from email.headerregistry import Address
from email.message import EmailMessage
from email.utils import formatdate, make_msgid, parseaddr
from enum import StrEnum
from typing import Self

from dispytchr.application.ports.outbound.email_sender import EmailNotSent, OutgoingEmail

_logger = logging.getLogger(__name__)


class SmtpSecurity(StrEnum):
    STARTTLS = "starttls"
    SSL = "ssl"
    NONE = "none"
    """Plain text, for a local Mailpit only: never use it with a real provider."""


class SmtpEmailSender:
    def __init__(
        self,
        *,
        host: str,
        port: int,
        sender: str,
        security: SmtpSecurity,
        timeout: float,
        username: str = "",
        password: str = "",
    ) -> None:
        self._host = host
        self._port = port
        self._sender = sender
        self._message_id_domain = parseaddr(sender)[1].rpartition("@")[2]
        self._security = security
        self._username = username
        self._password = password
        self._timeout = timeout

    @classmethod
    def from_values(
        cls,
        *,
        host: str,
        port: int,
        sender: str,
        security: str,
        timeout: float,
        username: str = "",
        password: str = "",
    ) -> Self:
        """Build the sender from plain configuration values, e.g. `security="starttls"`.

        Raises `ValueError` for an unknown security mode.
        """
        return cls(
            host=host,
            port=port,
            sender=sender,
            security=SmtpSecurity(security),
            timeout=timeout,
            username=username,
            password=password,
        )

    def send(self, email: OutgoingEmail) -> None:
        recipient = self._recipient(email)
        try:
            message = self._message(email, recipient)
            smtp = self._connect()
        except (OSError, ValueError) as error:  # smtplib and ssl errors are OSError
            raise EmailNotSent(self.error_summary(error)) from error
        try:
            if self._username:
                smtp.login(self._username, self._password)
            smtp.send_message(message, to_addrs=[recipient.addr_spec])
        except (OSError, ValueError) as error:
            raise EmailNotSent(self.error_summary(error)) from error
        finally:
            self._quit(smtp)
        _logger.info("email accepted", extra={"smtp_server": f"{self._host}:{self._port}"})

    def _connect(self) -> smtplib.SMTP:
        if self._security is SmtpSecurity.SSL:
            return smtplib.SMTP_SSL(
                self._host, self._port, timeout=self._timeout, context=ssl.create_default_context()
            )
        smtp = smtplib.SMTP(self._host, self._port, timeout=self._timeout)
        if self._security is SmtpSecurity.STARTTLS:
            try:
                smtp.starttls(context=ssl.create_default_context())
            except BaseException:
                smtp.close()
                raise
        return smtp

    def _message(self, email: OutgoingEmail, recipient: Address) -> EmailMessage:
        message = EmailMessage()
        message["From"] = self._sender
        message["To"] = recipient
        message["Subject"] = email.subject
        message["Date"] = formatdate(usegmt=True)
        message["Message-ID"] = make_msgid(domain=self._message_id_domain)
        message.set_content(email.text_body)
        message.add_alternative(email.html_body, subtype="html")
        for attachment in email.attachments:
            maintype, subtype = attachment.media_type.split("/", 1)
            message.add_attachment(
                attachment.content, maintype, subtype, filename=attachment.filename
            )
        return message

    @classmethod
    def error_summary(cls, error: OSError | ValueError) -> str:
        """A short, fixed summary of an SMTP error: safe to store, never holds an address."""
        # smtplib turns a timeout while reading a reply into `SMTPServerDisconnected`.
        if cls._caused_by(error, TimeoutError):
            return "smtp timeout"
        match error:
            case ConnectionRefusedError():
                return "smtp connection refused"
            case smtplib.SMTPAuthenticationError():
                return "smtp authentication failed"
            case smtplib.SMTPRecipientsRefused():
                return "smtp recipient refused"
            case smtplib.SMTPSenderRefused():
                return "smtp sender refused"
            case smtplib.SMTPResponseException():
                return f"smtp error {error.smtp_code}"
            case smtplib.SMTPServerDisconnected():
                return "smtp server disconnected"
            case ssl.SSLError():
                return "smtp tls error"
            case smtplib.SMTPException():
                return "smtp error"
            case ValueError():
                return "smtp invalid message"
            case _:
                return "smtp connection error"

    @staticmethod
    def _recipient(email: OutgoingEmail) -> Address:
        """The stored address, exactly, or `EmailNotSent`.

        `Email` accepts forms such as `x<victim@other.org>` or `(x)victim@other.org`, which a
        mail parser reads as another mailbox: each would be a new contact, free of the
        cooldown. The header never chooses the recipient.
        """
        try:
            recipient = Address(addr_spec=email.to.value)
        except (ValueError, MessageError) as error:
            raise EmailNotSent("smtp invalid recipient") from error
        if recipient.addr_spec != email.to.value:
            raise EmailNotSent("smtp invalid recipient")
        return recipient

    @staticmethod
    def _quit(smtp: smtplib.SMTP) -> None:
        # The message is already accepted or refused: a failed goodbye changes nothing.
        try:
            smtp.quit()
        except OSError:
            smtp.close()

    @staticmethod
    def _caused_by(error: BaseException, kind: type[BaseException]) -> bool:
        current: BaseException | None = error
        while current is not None:
            if isinstance(current, kind):
                return True
            current = current.__cause__ or current.__context__
        return False
