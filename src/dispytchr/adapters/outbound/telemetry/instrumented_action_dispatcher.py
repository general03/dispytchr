import time

from opentelemetry.metrics import MeterProvider
from opentelemetry.trace import Status, StatusCode, TracerProvider

from dispytchr.adapters.outbound.telemetry.names import (
    ACTION_DURATION,
    ACTION_NAME,
    ACTION_OUTCOME,
    ACTION_TEMPLATE,
    SCOPE,
)
from dispytchr.application.ports.outbound.action_dispatcher import ActionDispatcher, ActionFailed
from dispytchr.domain.model.action import Action, EmailAction
from dispytchr.domain.model.action_attempt import AttemptOutcome
from dispytchr.domain.model.contact import Contact
from dispytchr.domain.model.customer_request import CustomerRequest


class InstrumentedActionDispatcher:
    """Wraps an `ActionDispatcher` in a span `action <name>` and measures each run."""

    def __init__(
        self,
        dispatcher: ActionDispatcher,
        tracer_provider: TracerProvider,
        meter_provider: MeterProvider,
    ) -> None:
        self._dispatcher = dispatcher
        self._tracer = tracer_provider.get_tracer(SCOPE)
        self._duration = meter_provider.get_meter(SCOPE).create_histogram(
            ACTION_DURATION, unit="s", description="Duration of action runs"
        )

    def run(self, action: Action, request: CustomerRequest, contact: Contact) -> None:
        attributes = {ACTION_NAME: action.name}
        if isinstance(action, EmailAction):
            attributes[ACTION_TEMPLATE] = action.template
        with self._tracer.start_as_current_span(
            f"action {action.name}",
            attributes=attributes,
            record_exception=False,
            set_status_on_exception=False,
        ) as span:
            started = time.perf_counter()
            outcome = AttemptOutcome.SUCCEEDED
            try:
                self._dispatcher.run(action, request, contact)
            except ActionFailed as error:
                outcome = AttemptOutcome.FAILED
                span.set_status(Status(StatusCode.ERROR, str(error)))
                raise
            except Exception as error:
                # Only the type: unlike `ActionFailed`, the message is not a safe summary.
                outcome = AttemptOutcome.FAILED
                span.set_status(Status(StatusCode.ERROR, type(error).__name__))
                raise
            finally:
                self._duration.record(
                    time.perf_counter() - started,
                    {ACTION_NAME: action.name, ACTION_OUTCOME: outcome.value},
                )
