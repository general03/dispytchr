from typing import assert_never

from dispytchr.application.services.email_action_executor import EmailActionExecutor
from dispytchr.application.services.notification_action_executor import (
    NotificationActionExecutor,
)
from dispytchr.domain.model.action import Action, EmailAction, NotificationAction
from dispytchr.domain.model.contact import Contact
from dispytchr.domain.model.customer_request import CustomerRequest


class ActionRouter:
    """Runs each action with the executor of its type (implements `ActionDispatcher`)."""

    def __init__(
        self, emails: EmailActionExecutor, notifications: NotificationActionExecutor
    ) -> None:
        self._emails = emails
        self._notifications = notifications

    def run(self, action: Action, request: CustomerRequest, contact: Contact) -> None:
        match action:
            case EmailAction():
                self._emails.run(action, contact)
            case NotificationAction():
                self._notifications.run(request, contact)
            case _:  # pragma: no cover - mypy proves every action type is handled
                assert_never(action)
