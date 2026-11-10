from collections.abc import Sequence
from uuid import UUID

from sqlalchemy import Connection, select
from sqlalchemy.dialects.postgresql import insert

from dispytchr.adapters.outbound.postgres.mappers import (
    consent_rows,
    contact_from_rows,
    contact_to_row,
    request_from_row,
    request_to_row,
)
from dispytchr.adapters.outbound.postgres.tables import consents, contacts, customer_requests
from dispytchr.application.ports.outbound.storage import ContactAlreadyExists
from dispytchr.domain.model.contact import Contact
from dispytchr.domain.model.customer_request import CustomerRequest
from dispytchr.domain.model.email import Email
from dispytchr.domain.model.identifiers import ContactId


class SqlContactRepository:
    def __init__(self, connection: Connection) -> None:
        self._connection = connection

    def get_by_email(self, email: Email) -> Contact | None:
        row = (
            self._connection.execute(select(contacts).where(contacts.c.email == email.value))
            .mappings()
            .one_or_none()
        )
        if row is None:
            return None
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

    def list_for_contact(self, contact_id: ContactId) -> Sequence[CustomerRequest]:
        rows = self._connection.execute(
            select(customer_requests)
            .where(customer_requests.c.contact_id == contact_id.value)
            .order_by(customer_requests.c.received_at, customer_requests.c.id)
        ).mappings()
        return [request_from_row(row) for row in rows]
