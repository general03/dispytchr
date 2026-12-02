import logging
from uuid import UUID

import pytest

from dispytchr.adapters.outbound.telemetry.capture_observer import OtelCaptureObserver
from dispytchr.adapters.outbound.telemetry.setup import Telemetry
from dispytchr.domain.model.action_attempt import ActionAttempt
from dispytchr.domain.model.customer_request import CustomerRequest
from dispytchr.domain.model.identifiers import ContactId, RequestId, SourceId
from dispytchr.domain.model.pending_action import PendingAction
from tests.unit.fakes import FixedClock
from tests.unit.in_memory_telemetry import InMemoryTelemetry

SOURCE = SourceId("example-signup")
REQUEST_ID = RequestId(UUID(int=7))
NOW = FixedClock().now()
LOGGER = "dispytchr.adapters.outbound.telemetry.capture_observer"


@pytest.fixture
def memory() -> InMemoryTelemetry:
    return InMemoryTelemetry.new()


@pytest.fixture
def observer(memory: InMemoryTelemetry) -> OtelCaptureObserver:
    return OtelCaptureObserver(memory.telemetry.meter_provider)


def request() -> CustomerRequest:
    return CustomerRequest.receive(
        id=REQUEST_ID,
        contact_id=ContactId(UUID(int=1)),
        source_id=SOURCE,
        received_at=NOW,
        payload={"email": "alice@example.com"},
    )


def fields(record: logging.LogRecord, *names: str) -> dict[str, object]:
    return {name: getattr(record, name, None) for name in names}


def test_capture_is_counted_per_source(
    observer: OtelCaptureObserver, memory: InMemoryTelemetry
) -> None:
    observer.request_captured(request())
    observer.request_captured(request())

    assert memory.metric_points("dispytchr.requests.captured") == [
        {"dispytchr.source.id": "example-signup", "value": 2}
    ]


def test_capture_is_logged_with_ids_only(
    observer: OtelCaptureObserver, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.INFO, logger=LOGGER):
        observer.request_captured(request())

    [record] = caplog.records
    assert record.levelno == logging.INFO
    assert record.getMessage() == "request captured"
    assert fields(record, "request_id", "source_id") == {
        "request_id": str(REQUEST_ID),
        "source_id": "example-signup",
    }
    assert "alice@example.com" not in str(vars(record))


def test_attempts_are_counted_per_source_action_and_outcome(
    observer: OtelCaptureObserver, memory: InMemoryTelemetry
) -> None:
    observer.action_attempted(SOURCE, ActionAttempt.succeeded(REQUEST_ID, "send-welcome", NOW))
    observer.action_attempted(SOURCE, ActionAttempt.skipped(REQUEST_ID, "send-welcome", NOW))
    observer.action_attempted(
        SOURCE, ActionAttempt.failed(REQUEST_ID, "send-welcome", NOW, "smtp timeout")
    )

    points = memory.metric_points("dispytchr.action.attempts")
    assert sorted(points, key=lambda p: str(p["dispytchr.action.outcome"])) == [
        {
            "dispytchr.source.id": "example-signup",
            "dispytchr.action.name": "send-welcome",
            "dispytchr.action.outcome": outcome,
            "value": 1,
        }
        for outcome in ("failed", "skipped", "succeeded")
    ]


@pytest.mark.parametrize(
    "attempt",
    [
        ActionAttempt.succeeded(REQUEST_ID, "send-welcome", NOW),
        ActionAttempt.skipped(REQUEST_ID, "send-welcome", NOW),
    ],
    ids=["succeeded", "skipped"],
)
def test_attempt_is_logged_as_info(
    observer: OtelCaptureObserver, caplog: pytest.LogCaptureFixture, attempt: ActionAttempt
) -> None:
    with caplog.at_level(logging.INFO, logger=LOGGER):
        observer.action_attempted(SOURCE, attempt)

    [record] = caplog.records
    assert record.levelno == logging.INFO
    assert fields(record, "request_id", "source_id", "action_name", "outcome") == {
        "request_id": str(REQUEST_ID),
        "source_id": "example-signup",
        "action_name": "send-welcome",
        "outcome": attempt.outcome.value,
    }
    assert not hasattr(record, "error_summary")


def test_failed_attempt_is_logged_as_warning_with_its_summary(
    observer: OtelCaptureObserver, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.INFO, logger=LOGGER):
        observer.action_attempted(
            SOURCE, ActionAttempt.failed(REQUEST_ID, "send-welcome", NOW, "smtp timeout")
        )

    [record] = caplog.records
    assert record.levelno == logging.WARNING
    assert fields(record, "request_id", "action_name", "outcome", "error_summary") == {
        "request_id": str(REQUEST_ID),
        "action_name": "send-welcome",
        "outcome": "failed",
        "error_summary": "smtp timeout",
    }


def test_observer_works_without_export(caplog: pytest.LogCaptureFixture) -> None:
    observer = OtelCaptureObserver(Telemetry.disabled().meter_provider)

    with caplog.at_level(logging.INFO, logger=LOGGER):
        observer.request_captured(request())

    assert [r.getMessage() for r in caplog.records] == ["request captured"]


def test_failed_try_is_logged_as_warning_and_not_counted(
    observer: OtelCaptureObserver, caplog: pytest.LogCaptureFixture, memory: InMemoryTelemetry
) -> None:
    pending = PendingAction.queue(REQUEST_ID, "send-welcome", 0, NOW).record_failure(
        "smtp timeout", NOW
    )
    assert pending is not None

    with caplog.at_level(logging.INFO, logger=LOGGER):
        observer.action_try_failed(SOURCE, pending)

    [record] = caplog.records
    assert record.levelno == logging.WARNING
    assert record.getMessage() == "action try failed"
    assert fields(record, "request_id", "source_id", "action_name", "try", "error_summary") == {
        "request_id": str(REQUEST_ID),
        "source_id": "example-signup",
        "action_name": "send-welcome",
        "try": 1,
        "error_summary": "smtp timeout",
    }
    assert memory.metric_points("dispytchr.action.attempts") == []
