from uuid import UUID

import pytest
from opentelemetry.trace import StatusCode

from dispytchr.adapters.outbound.telemetry.instrumented_action_dispatcher import (
    InstrumentedActionDispatcher,
)
from dispytchr.adapters.outbound.telemetry.instrumented_email_sender import (
    InstrumentedEmailSender,
)
from dispytchr.application.ports.outbound.action_dispatcher import ActionFailed
from dispytchr.application.ports.outbound.email_sender import EmailNotSent, OutgoingEmail
from dispytchr.domain.model.action import Action, NotificationAction
from dispytchr.domain.model.contact import Contact
from dispytchr.domain.model.customer_request import CustomerRequest
from dispytchr.domain.model.email import Email
from dispytchr.domain.model.identifiers import ContactId, RequestId, SourceId
from tests.unit.fakes import FakeActionDispatcher, FakeEmailSender, FixedClock, welcome_action
from tests.unit.in_memory_telemetry import InMemoryTelemetry

ALICE = Email("alice@example.com")


@pytest.fixture
def memory() -> InMemoryTelemetry:
    return InMemoryTelemetry.new()


def contact() -> Contact:
    return Contact.new(ContactId(UUID(int=1)), ALICE, first_seen_at=FixedClock().now())


def request() -> CustomerRequest:
    return CustomerRequest.receive(
        RequestId(UUID(int=2)),
        ContactId(UUID(int=1)),
        SourceId("example-signup"),
        FixedClock().now(),
        {},
    )


def dispatcher_for(
    memory: InMemoryTelemetry, inner: FakeActionDispatcher
) -> InstrumentedActionDispatcher:
    return InstrumentedActionDispatcher(
        inner, memory.telemetry.tracer_provider, memory.telemetry.meter_provider
    )


def test_action_run_has_its_span(memory: InMemoryTelemetry) -> None:
    inner = FakeActionDispatcher()

    dispatcher_for(memory, inner).run(welcome_action(), request(), contact())

    assert inner.runs == [("send-welcome", ALICE)]
    span = memory.span("action send-welcome")
    assert dict(span.attributes or {}) == {
        "dispytchr.action.name": "send-welcome",
        "dispytchr.action.template": "welcome",
    }
    assert span.status.status_code is StatusCode.UNSET
    assert span.instrumentation_scope is not None
    assert span.instrumentation_scope.name == "dispytchr"


def test_notification_run_has_its_span_without_template(memory: InMemoryTelemetry) -> None:
    inner = FakeActionDispatcher()

    dispatcher_for(memory, inner).run(NotificationAction("notify-team"), request(), contact())

    span = memory.span("action notify-team")
    assert dict(span.attributes or {}) == {"dispytchr.action.name": "notify-team"}
    assert memory.metric_points("dispytchr.action.duration") == [
        {
            "dispytchr.action.name": "notify-team",
            "dispytchr.action.outcome": "succeeded",
            "value": 1,
        }
    ]


def test_failed_action_marks_its_span_and_is_raised_again(memory: InMemoryTelemetry) -> None:
    dispatcher = dispatcher_for(memory, FakeActionDispatcher(failing={"send-welcome"}))

    with pytest.raises(ActionFailed, match="smtp connection refused"):
        dispatcher.run(welcome_action(), request(), contact())

    span = memory.span("action send-welcome")
    assert span.status.status_code is StatusCode.ERROR
    assert span.status.description == "smtp connection refused"
    assert span.events == ()


def test_action_duration_is_recorded_per_outcome(memory: InMemoryTelemetry) -> None:
    inner = FakeActionDispatcher()
    dispatcher = dispatcher_for(memory, inner)
    dispatcher.run(welcome_action(), request(), contact())
    inner.failing = {"send-welcome"}
    with pytest.raises(ActionFailed):
        dispatcher.run(welcome_action(), request(), contact())

    points = memory.metric_points("dispytchr.action.duration")
    assert sorted(points, key=lambda p: str(p["dispytchr.action.outcome"])) == [
        {"dispytchr.action.name": "send-welcome", "dispytchr.action.outcome": outcome, "value": 1}
        for outcome in ("failed", "succeeded")
    ]


def email() -> OutgoingEmail:
    return OutgoingEmail(to=ALICE, subject="Welcome", text_body="Hi", html_body="<p>Hi</p>")


def test_email_send_has_its_span_without_address(memory: InMemoryTelemetry) -> None:
    inner = FakeEmailSender()

    InstrumentedEmailSender(inner, memory.telemetry.tracer_provider).send(email())

    assert inner.sent == [email()]
    span = memory.span("email send")
    assert dict(span.attributes or {}) == {}
    assert span.status.status_code is StatusCode.UNSET


def test_email_not_sent_marks_its_span_and_is_raised_again(memory: InMemoryTelemetry) -> None:
    sender = InstrumentedEmailSender(
        FakeEmailSender(error="smtp connection refused"), memory.telemetry.tracer_provider
    )

    with pytest.raises(EmailNotSent):
        sender.send(email())

    span = memory.span("email send")
    assert span.status.status_code is StatusCode.ERROR
    assert span.status.description == "smtp connection refused"
    assert "alice@example.com" not in span.to_json()


def test_email_span_is_a_child_of_the_action_span(memory: InMemoryTelemetry) -> None:
    sender = InstrumentedEmailSender(FakeEmailSender(), memory.telemetry.tracer_provider)

    class SendingDispatcher(FakeActionDispatcher):
        def run(self, action: Action, request: CustomerRequest, contact: Contact) -> None:
            sender.send(email())

    dispatcher_for(memory, SendingDispatcher()).run(welcome_action(), request(), contact())

    action, send = memory.span("action send-welcome"), memory.span("email send")
    assert send.parent is not None
    assert action.context is not None
    assert send.parent.span_id == action.context.span_id


class BrokenDispatcher(FakeActionDispatcher):
    def run(self, action: Action, request: CustomerRequest, contact: Contact) -> None:
        raise KeyError("alice@example.com")


def test_unexpected_error_is_a_failed_run_without_its_message(memory: InMemoryTelemetry) -> None:
    with pytest.raises(KeyError):
        dispatcher_for(memory, BrokenDispatcher()).run(welcome_action(), request(), contact())

    span = memory.span("action send-welcome")
    assert span.status.status_code is StatusCode.ERROR
    assert span.status.description == "KeyError"
    assert memory.metric_points("dispytchr.action.duration") == [
        {"dispytchr.action.name": "send-welcome", "dispytchr.action.outcome": "failed", "value": 1}
    ]
