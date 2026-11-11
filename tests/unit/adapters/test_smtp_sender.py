import pytest

from dispytchr.adapters.outbound.email.smtp_sender import SmtpEmailSender, SmtpSecurity


def build(security: str) -> SmtpEmailSender:
    return SmtpEmailSender.from_values(
        host="smtp.example",
        port=587,
        sender="hello@sender.example",
        security=security,
        timeout=10,
    )


@pytest.mark.parametrize("mode", list(SmtpSecurity))
def test_every_security_mode_is_accepted_as_plain_text(mode: SmtpSecurity) -> None:
    assert isinstance(build(mode.value), SmtpEmailSender)


def test_unknown_security_mode_is_rejected() -> None:
    with pytest.raises(ValueError, match="tls"):
        build("tls")
