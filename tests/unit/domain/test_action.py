from datetime import timedelta

import pytest

from dispytchr.domain.errors import DomainError, InvalidAction
from dispytchr.domain.model.action import DispatchPolicy, EmailAction, NotificationAction

ONE_HOUR = timedelta(hours=1)


def send_welcome(name: str = "send-welcome") -> EmailAction:
    return EmailAction(
        name=name,
        template="welcome",
        cooldown=ONE_HOUR,
        parameters={"link_url": "https://files.example/guide.pdf"},
    )


def test_email_action_keeps_its_declaration() -> None:
    action = send_welcome()

    assert action.name == "send-welcome"
    assert action.template == "welcome"
    assert action.cooldown == ONE_HOUR
    assert dict(action.parameters) == {"link_url": "https://files.example/guide.pdf"}


def test_email_action_parameters_cannot_be_changed_afterwards() -> None:
    parameters = {"link_url": "https://files.example/guide.pdf"}
    action = EmailAction("send-welcome", "welcome", ONE_HOUR, parameters)
    parameters["link_url"] = "https://evil.example"

    assert action.parameters["link_url"] == "https://files.example/guide.pdf"
    with pytest.raises(TypeError):
        action.parameters["link_url"] = "x"  # type: ignore[index]


@pytest.mark.parametrize(
    ("name", "template", "cooldown"),
    [
        pytest.param("", "welcome", ONE_HOUR, id="empty-name"),
        pytest.param("send-welcome", "", ONE_HOUR, id="empty-template"),
        pytest.param("send-welcome", "welcome", timedelta(0), id="zero-cooldown"),
        pytest.param("send-welcome", "welcome", -ONE_HOUR, id="negative-cooldown"),
    ],
)
def test_invalid_email_action_is_rejected(name: str, template: str, cooldown: timedelta) -> None:
    with pytest.raises(InvalidAction):
        EmailAction(name, template, cooldown)


def test_policy_keeps_the_declared_order() -> None:
    first, second = send_welcome("first"), send_welcome("second")

    assert DispatchPolicy((first, second)).actions == (first, second)


def test_policy_without_action_is_allowed() -> None:
    assert DispatchPolicy().actions == ()


def test_policy_rejects_duplicate_action_names() -> None:
    with pytest.raises(InvalidAction, match="send-welcome"):
        DispatchPolicy((send_welcome(), send_welcome("other"), send_welcome()))


def test_invalid_action_is_a_domain_error() -> None:
    assert issubclass(InvalidAction, DomainError)


def test_email_action_is_hashable() -> None:
    assert hash(send_welcome()) == hash(send_welcome())


def test_policy_finds_an_action_by_name() -> None:
    first, second = send_welcome("first"), send_welcome("second")
    policy = DispatchPolicy((first, second))

    assert policy.action_named("second") == second
    assert policy.action_named("missing") is None


def test_notification_action_has_no_cooldown() -> None:
    assert NotificationAction("notify-team").cooldown is None


def test_notification_action_needs_a_name() -> None:
    with pytest.raises(InvalidAction):
        NotificationAction("")


def test_policy_rejects_a_name_shared_by_an_email_and_a_notification() -> None:
    with pytest.raises(InvalidAction, match="send-welcome"):
        DispatchPolicy((send_welcome(), NotificationAction("send-welcome")))


def test_policy_mixes_email_and_notification_actions() -> None:
    email, notification = send_welcome(), NotificationAction("notify-team")

    assert DispatchPolicy((email, notification)).action_named("notify-team") == notification
