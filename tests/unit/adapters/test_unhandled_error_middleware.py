import asyncio
import logging

import pytest
from opentelemetry.trace import StatusCode
from starlette.types import Message, Receive, Scope, Send

from dispytchr.adapters.inbound.http.unhandled_error import UnhandledErrorMiddleware
from tests.unit.in_memory_telemetry import InMemoryTelemetry

SCOPE: Scope = {"type": "http", "method": "GET", "path": "/", "headers": []}
START: Message = {"type": "http.response.start", "status": 200, "headers": []}
PART: Message = {"type": "http.response.body", "body": b"part", "more_body": True}
END: Message = {"type": "http.response.body", "body": b"", "more_body": False}


async def receive() -> Message:
    return {"type": "http.request", "body": b"", "more_body": False}


def call(middleware: UnhandledErrorMiddleware, broken_connection: bool = False) -> list[Message]:
    sent: list[Message] = []

    async def send(message: Message) -> None:
        if broken_connection and sent:
            raise ConnectionResetError
        sent.append(message)

    asyncio.run(middleware(SCOPE, receive, send))
    return sent


def failing_after(*messages: Message) -> UnhandledErrorMiddleware:
    async def app(scope: Scope, receive: Receive, send: Send) -> None:
        for message in messages:
            await send(message)
        raise RuntimeError("alice@example.com")

    return UnhandledErrorMiddleware(app)


def test_error_after_the_response_started_ends_the_body(
    caplog: pytest.LogCaptureFixture,
) -> None:
    with caplog.at_level(logging.ERROR, logger="dispytchr"):
        sent = call(failing_after(START, PART))

    assert sent == [START, PART, END]
    assert [r.getMessage() for r in caplog.records] == ["unhandled error"]
    assert "alice@example.com" not in caplog.text


def test_error_after_the_response_ended_sends_nothing_more() -> None:
    assert call(failing_after(START, END)) == [START, END]


def test_broken_connection_is_not_answered() -> None:
    assert call(failing_after(START, PART), broken_connection=True) == [START]


def test_error_after_the_response_started_marks_the_request_span() -> None:
    memory = InMemoryTelemetry.new()
    tracer = memory.telemetry.tracer_provider.get_tracer("test")

    with tracer.start_as_current_span("request"):
        call(failing_after(START))

    status = memory.span("request").status
    assert status.status_code is StatusCode.ERROR
    assert status.description is None
