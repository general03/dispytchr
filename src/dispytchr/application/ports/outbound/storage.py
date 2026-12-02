from collections.abc import Callable, Sequence
from datetime import timedelta
from types import TracebackType
from typing import Protocol, Self

from dispytchr.domain.model.action_attempt import ActionAttempt
from dispytchr.domain.model.contact import ConsentPurpose, Contact
from dispytchr.domain.model.customer_request import CustomerRequest
from dispytchr.domain.model.email import Email
from dispytchr.domain.model.identifiers import ContactId, RequestId
from dispytchr.domain.model.pending_action import PendingAction
from dispytchr.domain.model.timestamp import Timestamp


class ContactAlreadyExists(Exception):
    """Another contact with the same email was saved first, e.g. by a concurrent request."""


class ContactRepository(Protocol):
    def get(self, contact_id: ContactId) -> Contact:
        """The contact with this id. Raises `LookupError` if there is none."""
        ...

    def get_by_email(self, email: Email) -> Contact | None: ...

    def with_active_consent(
        self, purpose: ConsentPurpose, since: Timestamp | None
    ) -> Sequence[Contact]:
        """Contacts with an active consent for `purpose`, oldest first consent first.

        With `since`, only those with a proof granted at or after it (a new or renewed
        consent).
        """
        ...

    def save(self, contact: Contact) -> None:
        """Insert the contact if new, and store the consent proofs not stored yet.

        Raises `ContactAlreadyExists` if another contact already has this email.
        """
        ...


class CustomerRequestRepository(Protocol):
    def add(self, request: CustomerRequest) -> None: ...

    def get(self, request_id: RequestId) -> CustomerRequest:
        """The request with this id. Raises `LookupError` if there is none."""
        ...

    def list_for_contact(self, contact_id: ContactId) -> Sequence[CustomerRequest]:
        """Requests of a contact, ordered by reception timestamp."""
        ...


class ActionAttemptRepository(Protocol):
    def add(self, attempt: ActionAttempt) -> None: ...

    def last_success(self, contact_id: ContactId, action_name: str) -> ActionAttempt | None:
        """Latest `succeeded` attempt of the action, over all requests of the contact."""
        ...


class PendingActionRepository(Protocol):
    """The queue of actions waiting for the worker."""

    def add(self, pending: PendingAction) -> None: ...

    def claim_due(self, now: Timestamp, lease: timedelta) -> PendingAction | None:
        """Lease the next action due at `now` that no other worker holds, or return None.

        Oldest due first, then in the order declared by the source. Nobody else can claim
        it until `now + lease`, so a worker that dies frees it after the lease.
        """
        ...

    def reschedule(self, pending: PendingAction) -> None:
        """Store its new due time, tries and error, and release its lease."""
        ...

    def remove(self, pending: PendingAction) -> None:
        """Delete it from the queue, once the action is finished."""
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

    @property
    def pending_actions(self) -> PendingActionRepository: ...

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
