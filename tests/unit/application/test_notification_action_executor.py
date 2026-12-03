from datetime import UTC, datetime
from uuid import UUID

import pytest

from dispytchr.application.ports.outbound.action_dispatcher import ActionFailed
from dispytchr.application.services.notification_action_executor import (
    NotificationActionExecutor,
)
from dispytchr.domain.errors import InvalidSource
from dispytchr.domain.model.action import NotificationAction
from dispytchr.domain.model.contact import ConsentProof, Contact
from dispytchr.domain.model.customer_request import CustomerRequest
from dispytchr.domain.model.email import Email
from dispytchr.domain.model.identifiers import ConsentId, ContactId, RequestId, SourceId
from dispytchr.domain.model.timestamp import Timestamp
from tests.unit.fakes import FakeTeamNotifier, example_source, welcome_action

NOW = Timestamp(datetime(2026, 12, 3, 12, 0, tzinfo=UTC))
SOURCE = SourceId("example-signup")
NOTIFY = NotificationAction("notify-team")


def request(n: int) -> CustomerRequest:
    return CustomerRequest.receive(RequestId(UUID(int=n)), ContactId(UUID(int=1)), SOURCE, NOW, {})


def alice(consented_through: int | None = None) -> Contact:
    contact = Contact.new(ContactId(UUID(int=1)), Email("alice@example.com"), NOW)
    if consented_through is not None:
        contact.record_newsletter_consent(
            ConsentProof(ConsentId(UUID(int=99)), NOW, SOURCE, request(consented_through).id, "v1")
        )
    return contact


def executor(notifier: FakeTeamNotifier) -> NotificationActionExecutor:
    return NotificationActionExecutor(notifier, [example_source(actions=(NOTIFY,))])


def test_request_with_newsletter_consent() -> None:
    notifier = FakeTeamNotifier()

    executor(notifier).run(request(10), alice(consented_through=10))

    assert notifier.texts == ["New request on example-signup (newsletter: yes)"]


def test_request_without_newsletter_consent() -> None:
    notifier = FakeTeamNotifier()

    executor(notifier).run(request(10), alice())

    assert notifier.texts == ["New request on example-signup (newsletter: no)"]


def test_consent_given_through_an_earlier_request_is_not_this_request() -> None:
    notifier = FakeTeamNotifier()

    executor(notifier).run(request(11), alice(consented_through=10))

    assert notifier.texts == ["New request on example-signup (newsletter: no)"]


def test_message_holds_no_email_address() -> None:
    notifier = FakeTeamNotifier()

    executor(notifier).run(request(10), alice(consented_through=10))

    assert "alice" not in notifier.texts[0]
    assert "example.com" not in notifier.texts[0]


def test_notifier_failure_becomes_an_action_failure_with_its_summary() -> None:
    notifier = FakeTeamNotifier(error="notification timeout")

    with pytest.raises(ActionFailed, match=r"^notification timeout$"):
        executor(notifier).run(request(10), alice())


def test_notification_action_without_notifier_is_rejected_and_named() -> None:
    with pytest.raises(InvalidSource, match="source example-signup, action notify-team"):
        NotificationActionExecutor(None, [example_source(actions=(NOTIFY,))])


def test_no_notification_action_needs_no_notifier() -> None:
    sources = [example_source(actions=(welcome_action(),))]

    with pytest.raises(ActionFailed):
        NotificationActionExecutor(None, sources).run(request(10), alice())
