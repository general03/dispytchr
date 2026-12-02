from dispytchr.application.ports.inbound.capture_request import (
    CaptureResult,
    IncomingCustomerRequest,
)
from dispytchr.application.ports.outbound.capture_observer import CaptureObserver
from dispytchr.application.ports.outbound.clock import Clock
from dispytchr.application.ports.outbound.id_generator import IdGenerator
from dispytchr.application.ports.outbound.source_catalog import SourceCatalog
from dispytchr.application.ports.outbound.storage import ContactAlreadyExists, UnitOfWorkFactory
from dispytchr.domain.model.contact import ConsentProof, Contact
from dispytchr.domain.model.customer_request import CustomerRequest
from dispytchr.domain.model.email import Email
from dispytchr.domain.model.identifiers import ConsentId, ContactId, RequestId
from dispytchr.domain.model.pending_action import PendingAction
from dispytchr.domain.model.source import Source


class CaptureRequest:
    """Stores a request with its contact and consent, and queues the source's actions.

    The actions are queued in the same transaction as the request, and run later by the
    worker (`RunPendingActions`): nothing is sent while the visitor waits.
    """

    def __init__(
        self,
        sources: SourceCatalog,
        unit_of_work: UnitOfWorkFactory,
        clock: Clock,
        ids: IdGenerator,
        observer: CaptureObserver,
    ) -> None:
        self._sources = sources
        self._unit_of_work = unit_of_work
        self._clock = clock
        self._ids = ids
        self._observer = observer

    def execute(self, incoming: IncomingCustomerRequest) -> CaptureResult:
        source = self._sources.get(incoming.source_id)
        email = Email.parse(incoming.email)
        request_id = RequestId(self._ids.new_id())
        try:
            self._store(incoming, source, email, request_id)
        except ContactAlreadyExists:
            # A concurrent request (e.g. a double click) created the contact first.
            # It is committed now, so a second attempt finds and reuses it.
            self._store(incoming, source, email, request_id)
        return CaptureResult(request_id=request_id)

    def _store(
        self, incoming: IncomingCustomerRequest, source: Source, email: Email, request_id: RequestId
    ) -> None:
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
            for position, action in enumerate(source.dispatch_policy.actions):
                uow.pending_actions.add(PendingAction.queue(request_id, action.name, position, now))
            uow.commit()
        self._observer.request_captured(request)
