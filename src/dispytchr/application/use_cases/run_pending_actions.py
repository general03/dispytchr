from datetime import timedelta

from dispytchr.application.ports.outbound.action_dispatcher import ActionDispatcher, ActionFailed
from dispytchr.application.ports.outbound.capture_observer import CaptureObserver
from dispytchr.application.ports.outbound.clock import Clock
from dispytchr.application.ports.outbound.source_catalog import SourceCatalog
from dispytchr.application.ports.outbound.storage import UnitOfWorkFactory
from dispytchr.domain.errors import UnknownSource
from dispytchr.domain.model.action import Action
from dispytchr.domain.model.action_attempt import ActionAttempt
from dispytchr.domain.model.contact import Contact
from dispytchr.domain.model.customer_request import CustomerRequest
from dispytchr.domain.model.identifiers import SourceId
from dispytchr.domain.model.pending_action import PendingAction
from dispytchr.domain.model.timestamp import Timestamp

LEASE = timedelta(minutes=5)
"""How long a claimed action stays reserved: longer than any provider timeout."""
NO_LONGER_DECLARED = "action no longer declared"


class RunPendingActions:
    """Runs the queued actions one at a time, for the worker.

    Each action is claimed, run outside any transaction (a slow provider must not hold a
    database connection), then finished (attempt stored, removed from the queue) or
    rescheduled after a failed try.
    """

    def __init__(
        self,
        sources: SourceCatalog,
        unit_of_work: UnitOfWorkFactory,
        clock: Clock,
        actions: ActionDispatcher,
        observer: CaptureObserver,
    ) -> None:
        self._sources = sources
        self._unit_of_work = unit_of_work
        self._clock = clock
        self._actions = actions
        self._observer = observer

    def run_next(self) -> bool:
        with self._unit_of_work() as uow:
            pending = uow.pending_actions.claim_due(self._clock.now(), LEASE)
            uow.commit()
        if pending is None:
            return False
        self._run(pending)
        return True

    def _run(self, pending: PendingAction) -> None:
        with self._unit_of_work() as uow:
            request = uow.requests.get(pending.request_id)
            contact = uow.contacts.get(request.contact_id)
        action = self._declared_action(request.source_id, pending.action_name)
        now = self._clock.now()
        if action is None:
            # The sources changed since the capture: nothing left to run.
            self._finish(
                request.source_id,
                pending,
                ActionAttempt.failed(
                    pending.request_id, pending.action_name, now, NO_LONGER_DECLARED
                ),
            )
        elif self._is_within_cooldown(action, contact, now):
            self._finish(
                request.source_id,
                pending,
                ActionAttempt.skipped(pending.request_id, action.name, now),
            )
        else:
            self._try(request, pending, action, contact)

    def _declared_action(self, source_id: SourceId, action_name: str) -> Action | None:
        try:
            source = self._sources.get(source_id.value)
        except UnknownSource:
            return None
        return source.dispatch_policy.action_named(action_name)

    def _is_within_cooldown(self, action: Action, contact: Contact, now: Timestamp) -> bool:
        if action.cooldown is None:
            return False
        with self._unit_of_work() as uow:
            last_success = uow.attempts.last_success(contact.id, action.name)
        return last_success is not None and last_success.is_within_cooldown(action.cooldown, now)

    def _try(
        self, request: CustomerRequest, pending: PendingAction, action: Action, contact: Contact
    ) -> None:
        try:
            self._actions.run(action, request, contact)
        except ActionFailed as error:
            self._fail(request.source_id, pending, str(error))
            return
        self._finish(
            request.source_id,
            pending,
            ActionAttempt.succeeded(pending.request_id, action.name, self._clock.now()),
        )

    def _fail(self, source_id: SourceId, pending: PendingAction, error_summary: str) -> None:
        now = self._clock.now()
        retried = pending.record_failure(error_summary, now)
        if retried is None:
            attempt = ActionAttempt.failed(
                pending.request_id, pending.action_name, now, error_summary
            )
            self._finish(source_id, pending, attempt)
            return
        with self._unit_of_work() as uow:
            uow.pending_actions.reschedule(retried)
            uow.commit()
        self._observer.action_try_failed(source_id, retried)

    def _finish(self, source_id: SourceId, pending: PendingAction, attempt: ActionAttempt) -> None:
        with self._unit_of_work() as uow:
            uow.attempts.add(attempt)
            uow.pending_actions.remove(pending)
            uow.commit()
        self._observer.action_attempted(source_id, attempt)
