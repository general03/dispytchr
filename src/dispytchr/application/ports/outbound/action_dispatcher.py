from typing import Protocol

from dispytchr.domain.model.action import Action
from dispytchr.domain.model.contact import Contact
from dispytchr.domain.model.customer_request import CustomerRequest


class ActionFailed(Exception):
    """An action could not be completed.

    The message is a short summary that is safe to store: no address, no message body.
    """


class ActionDispatcher(Protocol):
    def run(self, action: Action, request: CustomerRequest, contact: Contact) -> None:
        """Run the action for the request of the contact.

        Raises `ActionFailed` if it does not succeed.
        """
        ...
