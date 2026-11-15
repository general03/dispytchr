from dispytchr.application.ports.inbound.capture_request import (
    CaptureResult,
    IncomingCustomerRequest,
)
from dispytchr.application.ports.outbound.action_dispatcher import ActionDispatcher, ActionFailed
from dispytchr.application.ports.outbound.capture_observer import CaptureObserver
from dispytchr.application.ports.outbound.clock import Clock
from dispytchr.application.ports.outbound.id_generator import IdGenerator
from dispytchr.application.ports.outbound.source_catalog import SourceCatalog
from dispytchr.application.ports.outbound.storage import ContactAlreadyExists, UnitOfWorkFactory
from dispytchr.domain.model.action import Action
from dispytchr.domain.model.action_attempt import ActionAttempt, AttemptOutcome
from dispytchr.domain.model.contact import ConsentProof, Contact
from dispytchr.domain.model.customer_request import CustomerRequest
from dispytchr.domain.model.email import Email
from dispytchr.domain.model.identifiers import ConsentId, ContactId, RequestId
from dispytchr.domain.model.source import Source
from dispytchr.domain.model.timestamp import Timestamp


class CaptureRequest:
    def __init__(
        self,
        sources: SourceCatalog,
        unit_of_work: UnitOfWorkFactory,
        clock: Clock,
        ids: IdGenerator,
        actions: ActionDispatcher,
        observer: CaptureObserver,
    ) -> None:
        self._sources = sources
        self._unit_of_work = unit_of_work
        self._clock = clock
        self._ids = ids
        self._actions = actions
        self._observer = observer

    def execute(self, incoming: IncomingCustomerRequest) -> CaptureResult:
        source = self._sources.get(incoming.source_id)
        email = Email.parse(incoming.email)
        request_id = RequestId(self._ids.new_id())
        try:
            contact = self._store(incoming, source, email, request_id)
        except ContactAlreadyExists:
            # A concurrent request (e.g. a double click) created the contact first.
            # It is committed now, so a second attempt finds and reuses it.
            contact = self._store(incoming, source, email, request_id)
        attempts = [
            self._attempt(action, source, contact, request_id)
            for action in source.dispatch_policy.actions
        ]
        return CaptureResult(
            request_id=request_id,
            any_failed=any(a.outcome is AttemptOutcome.FAILED for a in attempts),
        )

    def _store(
        self, incoming: IncomingCustomerRequest, source: Source, email: Email, request_id: RequestId
    ) -> Contact:
        now = self._clock.now()
        with self._unit_of_work() as uow:
            contact = uow.contacts.get_by_email(email) or Contact.new(
                ContactId(self._ids.new_id()), email, first_seen_at=now
            )
            if incoming.newsletter_consent:
                contact.record_newsletter_consent(
                    ConsentProof(
                        id=ConsentId(self._ids.new_id()),
                        granted_at=now,
                        source_id=source.id,
                        request_id=request_id,
                        wording_version=source.consent_wording_version,
                    )
                )
            request = CustomerRequest.receive(
                id=request_id,
                contact_id=contact.id,
                source_id=source.id,
                received_at=now,
                payload={
                    "email": incoming.email,
                    "newsletter_consent": incoming.newsletter_consent,
                },
            )
            uow.contacts.save(contact)
            uow.requests.add(request)
            uow.commit()
        self._observer.request_captured(request)
        return contact

    def _attempt(
        self, action: Action, source: Source, contact: Contact, request_id: RequestId
    ) -> ActionAttempt:
        now = self._clock.now()
        if self._is_within_cooldown(action, contact, now):
            attempt = ActionAttempt.skipped(request_id, action.name, now)
        else:
            attempt = self._run(action, contact, request_id, now)
        with self._unit_of_work() as uow:
            uow.attempts.add(attempt)
            uow.commit()
        self._observer.action_attempted(source.id, attempt)
        return attempt

    def _is_within_cooldown(self, action: Action, contact: Contact, now: Timestamp) -> bool:
        with self._unit_of_work() as uow:
            last_success = uow.attempts.last_success(contact.id, action.name)
        return last_success is not None and last_success.is_within_cooldown(action.cooldown, now)

    # The action runs outside any unit of work: a slow SMTP server must not hold a
    # database connection.
    def _run(
        self, action: Action, contact: Contact, request_id: RequestId, now: Timestamp
    ) -> ActionAttempt:
        try:
            self._actions.run(action, contact)
        except ActionFailed as error:
            return ActionAttempt.failed(request_id, action.name, now, str(error))
        return ActionAttempt.succeeded(request_id, action.name, now)
