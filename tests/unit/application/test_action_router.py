from datetime import UTC, datetime
from uuid import UUID

import pytest

from dispytchr.application.ports.outbound.action_dispatcher import ActionDispatcher, ActionFailed
from dispytchr.application.services.action_router import ActionRouter
from dispytchr.application.services.email_action_executor import EmailActionExecutor
from dispytchr.application.services.email_template import EmailTemplate
from dispytchr.application.services.notification_action_executor import (
    NotificationActionExecutor,
)
from dispytchr.domain.model.action import NotificationAction
from dispytchr.domain.model.contact import Contact
from dispytchr.domain.model.customer_request import CustomerRequest
from dispytchr.domain.model.email import Email
from dispytchr.domain.model.identifiers import ContactId, RequestId, SourceId
from dispytchr.domain.model.timestamp import Timestamp
from tests.unit.fakes import FakeEmailSender, FakeTeamNotifier, example_source, welcome_action

NOW = Timestamp(datetime(2026, 12, 3, tzinfo=UTC))
ALICE = Contact.new(ContactId(UUID(int=1)), Email("alice@example.com"), NOW)
REQUEST = CustomerRequest.receive(
    RequestId(UUID(int=2)), ALICE.id, SourceId("example-signup"), NOW, {}
)
NOTIFY = NotificationAction("notify-team")
TEMPLATES = {"welcome": EmailTemplate("Hi", "$link_url", "$link_url")}


def router(sender: FakeEmailSender, notifier: FakeTeamNotifier) -> ActionDispatcher:
    sources = [example_source(actions=(welcome_action(), NOTIFY))]
    return ActionRouter(
        emails=EmailActionExecutor(sender=sender, templates=TEMPLATES, sources=sources),
        notifications=NotificationActionExecutor(notifier, sources),
    )


def test_email_action_goes_to_the_email_executor() -> None:
    sender, notifier = FakeEmailSender(), FakeTeamNotifier()

    router(sender, notifier).run(welcome_action(), REQUEST, ALICE)

    assert [email.to for email in sender.sent] == [Email("alice@example.com")]
    assert notifier.texts == []


def test_notification_action_goes_to_the_notification_executor() -> None:
    sender, notifier = FakeEmailSender(), FakeTeamNotifier()

    router(sender, notifier).run(NOTIFY, REQUEST, ALICE)

    assert notifier.texts == ["New request on example-signup (newsletter: no)"]
    assert sender.sent == []


def test_action_failure_passes_through() -> None:
    notifier = FakeTeamNotifier(error="notification refused: http 404")

    with pytest.raises(ActionFailed, match="http 404"):
        router(FakeEmailSender(), notifier).run(NOTIFY, REQUEST, ALICE)
