from collections.abc import Callable, Sequence
from types import TracebackType
from typing import Protocol, Self

from dispytchr.domain.model.action_attempt import ActionAttempt
from dispytchr.domain.model.contact import Contact
from dispytchr.domain.model.customer_request import CustomerRequest
from dispytchr.domain.model.email import Email
from dispytchr.domain.model.identifiers import ContactId


class ContactAlreadyExists(Exception):
    """Another contact with the same email was saved first, e.g. by a concurrent request."""


class ContactRepository(Protocol):
    def get_by_email(self, email: Email) -> Contact | None: ...

    def save(self, contact: Contact) -> None:
        """Insert the contact if new, and store the consent proofs not stored yet.

        Raises `ContactAlreadyExists` if another contact already has this email.
        """
        ...


class CustomerRequestRepository(Protocol):
    def add(self, request: CustomerRequest) -> None: ...

    def list_for_contact(self, contact_id: ContactId) -> Sequence[CustomerRequest]:
        """Requests of a contact, ordered by reception timestamp."""
        ...


class ActionAttemptRepository(Protocol):
    def add(self, attempt: ActionAttempt) -> None: ...

    def last_success(self, contact_id: ContactId, action_name: str) -> ActionAttempt | None:
        """Latest `succeeded` attempt of the action, over all requests of the contact."""
        ...


class UnitOfWork(Protocol):
    """One atomic transaction over the knowledge base.

    Used as a context manager: changes are persisted only by `commit()`; leaving the
    block without committing (or with an exception) rolls everything back.
    """

    @property
    def contacts(self) -> ContactRepository: ...

    @property
    def requests(self) -> CustomerRequestRepository: ...

    @property
    def attempts(self) -> ActionAttemptRepository: ...

    def __enter__(self) -> Self: ...

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None: ...

    def commit(self) -> None: ...


type UnitOfWorkFactory = Callable[[], UnitOfWork]
"""Builds a fresh unit of work per use case execution (use cases run in a threadpool)."""
