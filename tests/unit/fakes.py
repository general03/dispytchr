"""In-memory fakes of the outbound ports, shared by unit and HTTP integration tests."""

import copy
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from types import TracebackType
from typing import Self
from uuid import UUID

from dispytchr.application.ports.outbound.storage import ContactAlreadyExists
from dispytchr.domain.errors import UnknownSource
from dispytchr.domain.model.contact import Contact
from dispytchr.domain.model.customer_request import CustomerRequest
from dispytchr.domain.model.email import Email
from dispytchr.domain.model.identifiers import ContactId, SourceId
from dispytchr.domain.model.source import RateLimit, Source, SourceKind
from dispytchr.domain.model.timestamp import Timestamp

SOLID_EBOOK_ORIGIN = "https://les-principes-solid-en-python.fr"


def solid_ebook_source(rate_limit: RateLimit | None = None) -> Source:
    return Source(
        id=SourceId("solid-ebook"),
        kind=SourceKind.PUBLIC,
        allowed_origins=(SOLID_EBOOK_ORIGIN,),
        consent_wording_version="2026-11-v1",
        **({"rate_limit": rate_limit} if rate_limit else {}),
    )


class FakeSourceCatalog:
    def __init__(self, sources: Iterable[Source] = ()) -> None:
        self._sources = {source.id.value: source for source in sources}

    def get(self, source_id: str) -> Source:
        try:
            return self._sources[source_id]
        except KeyError:
            raise UnknownSource(source_id) from None

    def all(self) -> Sequence[Source]:
        return tuple(self._sources.values())


class StorageFailure(Exception):
    pass


@dataclass
class FakeStore:
    """Committed state of the fake knowledge base."""

    contacts: dict[ContactId, Contact] = field(default_factory=dict)
    requests: list[CustomerRequest] = field(default_factory=list)
    fail_on_add_request: bool = False
    stale_email_reads: int = 0
    """How many next `get_by_email` calls return None even if the contact exists.

    Simulates a read that happens just before another request saves the contact."""
    commits: int = 0

    def unit_of_work(self) -> FakeUnitOfWork:
        return FakeUnitOfWork(self)

    def contact_by_email(self, email: str) -> Contact | None:
        return next((c for c in self.contacts.values() if c.email.value == email), None)


class FakeContactRepository:
    def __init__(self, contacts: dict[ContactId, Contact], store: FakeStore) -> None:
        self._contacts = contacts
        self._store = store

    def get_by_email(self, email: Email) -> Contact | None:
        if self._store.stale_email_reads:
            self._store.stale_email_reads -= 1
            return None
        found = next((c for c in self._contacts.values() if c.email == email), None)
        return copy.deepcopy(found)

    def save(self, contact: Contact) -> None:
        if any(c.email == contact.email and c.id != contact.id for c in self._contacts.values()):
            raise ContactAlreadyExists(contact.email.value)
        self._contacts[contact.id] = copy.deepcopy(contact)


class FakeCustomerRequestRepository:
    def __init__(self, requests: list[CustomerRequest], store: FakeStore) -> None:
        self._requests = requests
        self._store = store

    def add(self, request: CustomerRequest) -> None:
        if self._store.fail_on_add_request:
            raise StorageFailure("cannot store the request")
        self._requests.append(request)

    def list_for_contact(self, contact_id: ContactId) -> Sequence[CustomerRequest]:
        mine = (r for r in self._requests if r.contact_id == contact_id)
        return sorted(mine, key=lambda r: r.received_at)


class FakeUnitOfWork:
    """Works on a copy of the store; `commit()` publishes the copy."""

    def __init__(self, store: FakeStore) -> None:
        self._store = store
        self._contacts = copy.deepcopy(store.contacts)
        self._requests = list(store.requests)
        self.contacts = FakeContactRepository(self._contacts, store)
        self.requests = FakeCustomerRequestRepository(self._requests, store)

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        return None

    def commit(self) -> None:
        self._store.contacts = copy.deepcopy(self._contacts)
        self._store.requests = list(self._requests)
        self._store.commits += 1


class FixedClock:
    def __init__(self, now: datetime | None = None) -> None:
        self.current = now or datetime(2026, 11, 9, 12, 0, tzinfo=UTC)

    def now(self) -> Timestamp:
        return Timestamp(self.current)

    def advance(self, delta: timedelta) -> None:
        self.current += delta


class SequentialIds:
    def __init__(self) -> None:
        self._next = 1

    def new_id(self) -> UUID:
        value = UUID(int=self._next)
        self._next += 1
        return value
