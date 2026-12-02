from collections.abc import Sequence
from datetime import timedelta
from uuid import UUID

from sqlalchemy import ColumnElement, Connection, RowMapping, and_, func, or_, select
from sqlalchemy.dialects.postgresql import insert

from dispytchr.adapters.outbound.postgres.mappers import (
    attempt_from_row,
    attempt_to_row,
    consent_rows,
    contact_from_rows,
    contact_to_row,
    pending_from_row,
    pending_to_row,
    request_from_row,
    request_to_row,
)
from dispytchr.adapters.outbound.postgres.tables import (
    action_attempts,
    consents,
    contacts,
    customer_requests,
    pending_actions,
)
from dispytchr.application.ports.outbound.storage import ContactAlreadyExists
from dispytchr.domain.model.action_attempt import ActionAttempt, AttemptOutcome
from dispytchr.domain.model.contact import ConsentPurpose, Contact
from dispytchr.domain.model.customer_request import CustomerRequest
from dispytchr.domain.model.email import Email
from dispytchr.domain.model.identifiers import ContactId, RequestId
from dispytchr.domain.model.pending_action import PendingAction
from dispytchr.domain.model.timestamp import Timestamp


class SqlContactRepository:
    def __init__(self, connection: Connection) -> None:
        self._connection = connection

    def get(self, contact_id: ContactId) -> Contact:
        row = (
            self._connection.execute(select(contacts).where(contacts.c.id == contact_id.value))
            .mappings()
            .one_or_none()
        )
        if row is None:
            raise LookupError(f"no contact {contact_id}")
        return self._with_consents(row)

    def get_by_email(self, email: Email) -> Contact | None:
        row = (
            self._connection.execute(select(contacts).where(contacts.c.email == email.value))
            .mappings()
            .one_or_none()
        )
        return None if row is None else self._with_consents(row)

    def with_active_consent(
        self, purpose: ConsentPurpose, since: Timestamp | None
    ) -> Sequence[Contact]:
        first_granted = func.min(consents.c.granted_at)
        query = (
            select(contacts)
            .join(consents, consents.c.contact_id == contacts.c.id)
            .where(consents.c.purpose == purpose.value)
            .group_by(contacts.c.id)
            .order_by(first_granted, contacts.c.id)
        )
        if since is not None:
            query = query.having(func.max(consents.c.granted_at) >= since.value)
        rows = self._connection.execute(query).mappings().all()
        proofs = self._proofs_by_contact([row["id"] for row in rows])
        return [contact_from_rows(row, proofs.get(row["id"], [])) for row in rows]

    def _proofs_by_contact(self, contact_ids: Sequence[UUID]) -> dict[UUID, list[RowMapping]]:
        """The consents rows of all these contacts in one query, oldest first per contact."""
        proofs: dict[UUID, list[RowMapping]] = {}
        rows = self._connection.execute(
            select(consents)
            .where(consents.c.contact_id.in_(contact_ids))
            .order_by(consents.c.granted_at, consents.c.id)
        ).mappings()
        for row in rows:
            proofs.setdefault(row["contact_id"], []).append(row)
        return proofs

    def _with_consents(self, row: RowMapping) -> Contact:
        proofs = self._connection.execute(
            select(consents)
            .where(consents.c.contact_id == row["id"])
            .order_by(consents.c.granted_at, consents.c.id)
        ).mappings()
        return contact_from_rows(row, proofs)

    def save(self, contact: Contact) -> None:
        inserted = self._connection.execute(
            insert(contacts)
            .values(contact_to_row(contact))
            .on_conflict_do_nothing(index_elements=[contacts.c.email])
            .returning(contacts.c.id)
        ).scalar_one_or_none()
        if inserted is None and self._id_by_email(contact.email) != contact.id.value:
            raise ContactAlreadyExists(contact.email.value)
        rows = consent_rows(contact)
        if rows:
            self._connection.execute(
                insert(consents).on_conflict_do_nothing(index_elements=[consents.c.id]), rows
            )

    def _id_by_email(self, email: Email) -> UUID:
        contact_id: UUID = self._connection.execute(
            select(contacts.c.id).where(contacts.c.email == email.value)
        ).scalar_one()
        return contact_id


class SqlCustomerRequestRepository:
    def __init__(self, connection: Connection) -> None:
        self._connection = connection

    def add(self, request: CustomerRequest) -> None:
        self._connection.execute(customer_requests.insert().values(request_to_row(request)))

    def get(self, request_id: RequestId) -> CustomerRequest:
        row = (
            self._connection.execute(
                select(customer_requests).where(customer_requests.c.id == request_id.value)
            )
            .mappings()
            .one_or_none()
        )
        if row is None:
            raise LookupError(f"no request {request_id}")
        return request_from_row(row)

    def list_for_contact(self, contact_id: ContactId) -> Sequence[CustomerRequest]:
        rows = self._connection.execute(
            select(customer_requests)
            .where(customer_requests.c.contact_id == contact_id.value)
            .order_by(customer_requests.c.received_at, customer_requests.c.id)
        ).mappings()
        return [request_from_row(row) for row in rows]


class SqlActionAttemptRepository:
    def __init__(self, connection: Connection) -> None:
        self._connection = connection

    def add(self, attempt: ActionAttempt) -> None:
        self._connection.execute(action_attempts.insert().values(attempt_to_row(attempt)))

    def last_success(self, contact_id: ContactId, action_name: str) -> ActionAttempt | None:
        row = (
            self._connection.execute(
                select(action_attempts)
                .join(customer_requests, action_attempts.c.request_id == customer_requests.c.id)
                .where(
                    customer_requests.c.contact_id == contact_id.value,
                    action_attempts.c.action_name == action_name,
                    action_attempts.c.outcome == AttemptOutcome.SUCCEEDED.value,
                )
                .order_by(action_attempts.c.attempted_at.desc())
                .limit(1)
            )
            .mappings()
            .one_or_none()
        )
        return None if row is None else attempt_from_row(row)


class SqlPendingActionRepository:
    def __init__(self, connection: Connection) -> None:
        self._connection = connection

    def add(self, pending: PendingAction) -> None:
        self._connection.execute(pending_actions.insert().values(pending_to_row(pending)))

    def claim_due(self, now: Timestamp, lease: timedelta) -> PendingAction | None:
        # SKIP LOCKED: a row another worker is claiming right now is skipped, not waited for.
        # The row lock ends with the transaction; the lease then keeps the row reserved.
        row = (
            self._connection.execute(
                select(pending_actions)
                .where(
                    pending_actions.c.due_at <= now.value,
                    or_(
                        pending_actions.c.locked_until.is_(None),
                        pending_actions.c.locked_until < now.value,
                    ),
                )
                .order_by(pending_actions.c.due_at, pending_actions.c.position)
                .limit(1)
                .with_for_update(skip_locked=True)
            )
            .mappings()
            .one_or_none()
        )
        if row is None:
            return None
        pending = pending_from_row(row)
        self._connection.execute(
            pending_actions.update()
            .where(self._key(pending))
            .values(locked_until=now.value + lease)
        )
        return pending

    def reschedule(self, pending: PendingAction) -> None:
        self._connection.execute(
            pending_actions.update()
            .where(self._key(pending))
            .values(
                tries=pending.tries,
                due_at=pending.due_at.value,
                last_error=pending.last_error,
                locked_until=None,
            )
        )

    def remove(self, pending: PendingAction) -> None:
        self._connection.execute(pending_actions.delete().where(self._key(pending)))

    @staticmethod
    def _key(pending: PendingAction) -> ColumnElement[bool]:
        return and_(
            pending_actions.c.request_id == pending.request_id.value,
            pending_actions.c.action_name == pending.action_name,
        )
