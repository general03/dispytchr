from datetime import UTC, datetime, timedelta
from uuid import UUID

import pytest

from dispytchr.application.ports.outbound.action_dispatcher import ActionFailed
from dispytchr.application.ports.outbound.email_sender import OutgoingEmail
from dispytchr.application.services.email_action_executor import EmailActionExecutor
from dispytchr.application.services.email_template import EmailTemplate
from dispytchr.domain.errors import InvalidSource
from dispytchr.domain.model.action import EmailAction, NotificationAction
from dispytchr.domain.model.contact import Contact
from dispytchr.domain.model.email import Email
from dispytchr.domain.model.identifiers import ContactId
from dispytchr.domain.model.timestamp import Timestamp
from tests.unit.fakes import LINK_URL, FakeEmailSender, example_source, welcome_action

TEMPLATES = {
    "welcome": EmailTemplate(
        subject="Your guide",
        text_body="Get it here: $link_url",
        html_body='<a href="$link_url">Download</a>',
    )
}
ALICE = Contact.new(
    ContactId(UUID(int=1)),
    Email("alice@example.com"),
    Timestamp(datetime(2026, 11, 10, tzinfo=UTC)),
)


def executor(sender: FakeEmailSender) -> EmailActionExecutor:
    source = example_source(actions=(welcome_action(),))
    return EmailActionExecutor(sender=sender, templates=TEMPLATES, sources=[source])


def test_renders_the_template_and_sends_it_to_the_contact() -> None:
    sender = FakeEmailSender()

    executor(sender).run(welcome_action(), ALICE)

    assert sender.sent == [
        OutgoingEmail(
            to=Email("alice@example.com"),
            subject="Your guide",
            text_body=f"Get it here: {LINK_URL}",
            html_body=f'<a href="{LINK_URL}">Download</a>',
        )
    ]


def test_parameters_are_escaped_in_the_html_part_only() -> None:
    template = EmailTemplate("$url", "$url", '<a href="$url">x</a>')

    email = template.render(Email("a@example.com"), {"url": "https://x.example/?a=1&b=<2>"})

    assert email.subject == email.text_body == "https://x.example/?a=1&b=<2>"
    assert email.html_body == '<a href="https://x.example/?a=1&amp;b=&lt;2&gt;">x</a>'


def test_sender_failure_becomes_an_action_failure_with_its_summary() -> None:
    sender = FakeEmailSender(error="smtp timeout")

    with pytest.raises(ActionFailed, match=r"^smtp timeout$"):
        executor(sender).run(welcome_action(), ALICE)


def test_template_lists_its_placeholders() -> None:
    template = EmailTemplate("Hi $name", "$url", "${url} $$not_a_placeholder")

    assert template.placeholders == {"name", "url"}


# Validation when the executor is built


def test_unknown_template_is_rejected_and_named() -> None:
    source = example_source(actions=(welcome_action(),))

    with pytest.raises(InvalidSource, match=r"example-signup.*send-welcome.*'welcome'"):
        EmailActionExecutor(sender=FakeEmailSender(), templates={}, sources=[source])


def test_missing_parameter_is_rejected_and_named() -> None:
    without_url = EmailAction("send-welcome", "welcome", cooldown=timedelta(hours=1))
    source = example_source(actions=(without_url,))

    with pytest.raises(InvalidSource, match=r"example-signup.*send-welcome.*link_url"):
        EmailActionExecutor(sender=FakeEmailSender(), templates=TEMPLATES, sources=[source])


def test_source_without_action_needs_no_template() -> None:
    assert EmailActionExecutor(sender=FakeEmailSender(), templates={}, sources=[example_source()])


def test_notification_action_needs_no_template() -> None:
    source = example_source(actions=(NotificationAction("notify-team"),))

    assert EmailActionExecutor(sender=FakeEmailSender(), templates={}, sources=[source])
