import logging

from opentelemetry.metrics import MeterProvider

from dispytchr.adapters.outbound.telemetry.names import (
    ACTION_ATTEMPTS,
    ACTION_NAME,
    ACTION_OUTCOME,
    REQUESTS_CAPTURED,
    SCOPE,
    SOURCE_ID,
)
from dispytchr.domain.model.action_attempt import ActionAttempt, AttemptOutcome
from dispytchr.domain.model.customer_request import CustomerRequest
from dispytchr.domain.model.identifiers import SourceId
from dispytchr.domain.model.pending_action import PendingAction

_logger = logging.getLogger(__name__)


class OtelCaptureObserver:
    """Counts captures and finished actions, and logs them and each failed try with ids only."""

    def __init__(self, meter_provider: MeterProvider) -> None:
        meter = meter_provider.get_meter(SCOPE)
        self._captured = meter.create_counter(
            REQUESTS_CAPTURED, unit="{request}", description="Requests stored, per source"
        )
        self._attempts = meter.create_counter(
            ACTION_ATTEMPTS,
            unit="{attempt}",
            description="Action attempts, per source, action and outcome",
        )

    def request_captured(self, request: CustomerRequest) -> None:
        self._captured.add(1, {SOURCE_ID: request.source_id.value})
        _logger.info(
            "request captured",
            extra={"request_id": str(request.id), "source_id": request.source_id.value},
        )

    def action_attempted(self, source_id: SourceId, attempt: ActionAttempt) -> None:
        self._attempts.add(
            1,
            {
                SOURCE_ID: source_id.value,
                ACTION_NAME: attempt.action_name,
                ACTION_OUTCOME: attempt.outcome.value,
            },
        )
        failed = attempt.outcome is AttemptOutcome.FAILED
        _logger.log(
            logging.WARNING if failed else logging.INFO,
            "action failed" if failed else "action attempted",
            extra={
                "request_id": str(attempt.request_id),
                "source_id": source_id.value,
                "action_name": attempt.action_name,
                "outcome": attempt.outcome.value,
                **({"error_summary": attempt.error_summary} if failed else {}),
            },
        )

    def action_try_failed(self, source_id: SourceId, pending: PendingAction) -> None:
        _logger.warning(
            "action try failed",
            extra={
                "request_id": str(pending.request_id),
                "source_id": source_id.value,
                "action_name": pending.action_name,
                "try": pending.tries,
                "error_summary": pending.last_error,
                "next_try_at": str(pending.due_at),
            },
        )
