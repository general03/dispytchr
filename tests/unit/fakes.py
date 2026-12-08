"""In-memory fakes of the outbound ports, shared by unit and HTTP integration tests."""

import copy
import hashlib
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from types import TracebackType
from typing import Self
from uuid import UUID

from dispytchr.application.ports.outbound.action_dispatcher import ActionFailed
from dispytchr.application.ports.outbound.email_sender import EmailNotSent, OutgoingEmail
from dispytchr.application.ports.outbound.storage import ContactAlreadyExists
from dispytchr.application.ports.outbound.team_notifier import NotificationNotSent
from dispytchr.domain.errors import UnknownSource
from dispytchr.domain.model.action import Action, EmailAction
from dispytchr.domain.model.action_attempt import ActionAttempt, AttemptOutcome
from dispytchr.domain.model.contact import ConsentPurpose, Contact
from dispytchr.domain.model.customer_request import CustomerRequest
from dispytchr.domain.model.email import Email
from dispytchr.domain.model.identifiers import ContactId, RequestId, SourceId
from dispytchr.domain.model.pending_action import PendingAction
from dispytchr.domain.model.source import (
    DEFAULT_RATE_LIMIT,
    DeclaredSources,
    RateLimit,
    Source,
    SourceKind,
)
from dispytchr.domain.model.timestamp import Timestamp

EXAMPLE_ORIGIN = "https://www.example.org"
LINK_URL = "https://files.example/guide.pdf"
SERVER_KEY = "s3cret-example-key"


def welcome_action(name: str = "send-welcome") -> EmailAction:
    return EmailAction(
        name=name,
        template="welcome",
        cooldown=timedelta(hours=1),
        parameters={"link_url": LINK_URL},
    )


def example_source(rate_limit: RateLimit | None = None, actions: tuple[Action, ...] = ()) -> Source:
    return Source(
        id=SourceId("example-signup"),
        kind=SourceKind.PUBLIC,
        allowed_origins=(EXAMPLE_ORIGIN,),
        consent_wording_version="2026-11-v1",
        actions=actions,
        rate_limit=rate_limit or DEFAULT_RATE_LIMIT,
    )


def example_server_source(rate_limit: RateLimit | None = None) -> Source:
    return Source(
        id=SourceId("example-backend"),
        kind=SourceKind.SERVER,
        key_sha256=hashlib.sha256(SERVER_KEY.encode()).hexdigest(),
        consent_wording_version="2026-12-v1",
        rate_limit=rate_limit or DEFAULT_RATE_LIMIT,
    )


class FakeSourceCatalog:
    def __init__(self, sources: Iterable[Source] = ()) -> None:
        declared = DeclaredSources(tuple(sources))
        self._sources = {source.id.value: source for source in declared.sources}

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
    attempts: list[ActionAttempt] = field(default_factory=list)
    pending_actions: list[QueuedAction] = field(default_factory=list)
    fail_on_add_request: bool = False
    stale_email_reads: int = 0
    """How many next `get_by_email` calls return None even if the contact exists.

    Simulates a read that happens just before another request saves the contact."""
    commits: int = 0

    def unit_of_work(self) -> FakeUnitOfWork:
        return FakeUnitOfWork(self)

    def contact_by_email(self, email: str) -> Contact | None:
        return next((c for c in self.contacts.values() if c.email.value == email), None)

    def queued(self) -> list[PendingAction]:
        return [q.pending for q in self.pending_actions]


@dataclass
class QueuedAction:
    """A row of the fake `pending_actions` table."""

    pending: PendingAction
    locked_until: Timestamp | None = None


class FakeContactRepository:
    def __init__(self, contacts: dict[ContactId, Contact], store: FakeStore) -> None:
        self._contacts = contacts
        self._store = store

    def get(self, contact_id: ContactId) -> Contact:
        return copy.deepcopy(self._contacts[contact_id])

    def get_by_email(self, email: Email) -> Contact | None:
        if self._store.stale_email_reads:
            self._store.stale_email_reads -= 1
            return None
        found = next((c for c in self._contacts.values() if c.email == email), None)
        return copy.deepcopy(found)

    def with_active_consent(
        self, purpose: ConsentPurpose, since: Timestamp | None
    ) -> Sequence[Contact]:
        def matches(contact: Contact) -> bool:
            consent = contact.active_consent(purpose)
            return consent is not None and (
                since is None or any(p.granted_at >= since for p in consent.proofs)
            )

        def first_granted(contact: Contact) -> Timestamp:
            consent = contact.active_consent(purpose)
            assert consent is not None
            return consent.granted_at

        found = sorted(filter(matches, self._contacts.values()), key=first_granted)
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

    def get(self, request_id: RequestId) -> CustomerRequest:
        for request in self._requests:
            if request.id == request_id:
                return request
        raise LookupError(f"no request {request_id}")

    def list_for_contact(self, contact_id: ContactId) -> Sequence[CustomerRequest]:
        mine = (r for r in self._requests if r.contact_id == contact_id)
        return sorted(mine, key=lambda r: r.received_at)


class FakeActionAttemptRepository:
    def __init__(self, attempts: list[ActionAttempt], requests: list[CustomerRequest]) -> None:
        self._attempts = attempts
        self._requests = requests

    def add(self, attempt: ActionAttempt) -> None:
        # Same constraints as the `action_attempts` table: primary key and request reference.
        if any(
            (a.request_id, a.action_name) == (attempt.request_id, attempt.action_name)
            for a in self._attempts
        ):
            raise StorageFailure("duplicate action attempt")
        if all(r.id != attempt.request_id for r in self._requests):
            raise StorageFailure("action attempt of an unknown request")
        self._attempts.append(attempt)

    def last_success(self, contact_id: ContactId, action_name: str) -> ActionAttempt | None:
        requests_of_contact = {r.id for r in self._requests if r.contact_id == contact_id}
        successes = [
            a
            for a in self._attempts
            if a.request_id in requests_of_contact
            and a.action_name == action_name
            and a.outcome is AttemptOutcome.SUCCEEDED
        ]
        return max(successes, key=lambda a: a.attempted_at, default=None)


class FakePendingActionRepository:
    """Same rules as the `pending_actions` table: one row per request and action, a known
    request, and a lease that hides a claimed row from other claims until it ends."""

    def __init__(self, rows: list[QueuedAction], requests: list[CustomerRequest]) -> None:
        self._rows = rows
        self._requests = requests

    def add(self, pending: PendingAction) -> None:
        if self._find(pending) is not None:
            raise StorageFailure("duplicate pending action")
        if all(r.id != pending.request_id for r in self._requests):
            raise StorageFailure("pending action of an unknown request")
        self._rows.append(QueuedAction(pending))

    def claim_due(self, now: Timestamp, lease: timedelta) -> PendingAction | None:
        free = [
            row
            for row in self._rows
            if row.pending.due_at <= now and (row.locked_until is None or row.locked_until < now)
        ]
        if not free:
            return None
        row = min(free, key=lambda r: (r.pending.due_at, r.pending.position))
        row.locked_until = Timestamp(now.value + lease)
        return row.pending

    def reschedule(self, pending: PendingAction) -> None:
        row = self._find(pending)
        assert row is not None, "rescheduling an action that is not queued"
        row.pending, row.locked_until = pending, None

    def remove(self, pending: PendingAction) -> None:
        row = self._find(pending)
        assert row is not None, "removing an action that is not queued"
        self._rows.remove(row)

    def _find(self, pending: PendingAction) -> QueuedAction | None:
        key = (pending.request_id, pending.action_name)
        return next(
            (r for r in self._rows if (r.pending.request_id, r.pending.action_name) == key), None
        )


class FakeUnitOfWork:
    """Works on a copy of the store; `commit()` publishes the copy."""

    def __init__(self, store: FakeStore) -> None:
        self._store = store
        self._contacts = copy.deepcopy(store.contacts)
        self._requests = list(store.requests)
        self._attempts = list(store.attempts)
        self._pending_actions = copy.deepcopy(store.pending_actions)
        self.contacts = FakeContactRepository(self._contacts, store)
        self.requests = FakeCustomerRequestRepository(self._requests, store)
        self.attempts = FakeActionAttemptRepository(self._attempts, self._requests)
        self.pending_actions = FakePendingActionRepository(self._pending_actions, self._requests)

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
        self._store.attempts = list(self._attempts)
        self._store.pending_actions = copy.deepcopy(self._pending_actions)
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


class FakeActionDispatcher:
    """Records the actions it runs; fails those named in `failing` like a real executor."""

    def __init__(self, failing: Iterable[str] = ()) -> None:
        self.failing = set(failing)
        self.runs: list[tuple[str, Email]] = []
        self.requests: list[RequestId] = []

    def run(self, action: Action, request: CustomerRequest, contact: Contact) -> None:
        self.runs.append((action.name, contact.email))
        self.requests.append(request.id)
        if action.name in self.failing:
            raise ActionFailed("smtp connection refused")


class FakeEmailSender:
    def __init__(self, error: str | None = None) -> None:
        self.error = error
        self.sent: list[OutgoingEmail] = []

    def send(self, email: OutgoingEmail) -> None:
        if self.error is not None:
            raise EmailNotSent(self.error)
        self.sent.append(email)


class FakeTeamNotifier:
    """Records the posted texts; fails with `error` like the Slack adapter."""

    def __init__(self, error: str | None = None) -> None:
        self.error = error
        self.texts: list[str] = []

    def notify(self, text: str) -> None:
        if self.error is not None:
            raise NotificationNotSent(self.error)
        self.texts.append(text)


class FakeCaptureObserver:
    """Records what the use case reports, in order."""

    def __init__(self) -> None:
        self.captured: list[RequestId] = []
        self.attempts: list[tuple[SourceId, ActionAttempt]] = []
        self.failed_tries: list[tuple[SourceId, PendingAction]] = []

    def request_captured(self, request: CustomerRequest) -> None:
        self.captured.append(request.id)

    def action_attempted(self, source_id: SourceId, attempt: ActionAttempt) -> None:
        self.attempts.append((source_id, attempt))

    def action_try_failed(self, source_id: SourceId, pending: PendingAction) -> None:
        self.failed_tries.append((source_id, pending))
