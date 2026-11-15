import traceback

import pytest
from opentelemetry._logs import LogRecord
from opentelemetry.sdk._logs import ReadableLogRecord
from opentelemetry.sdk._logs.export import InMemoryLogRecordExporter, LogRecordExportResult
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import Event, ReadableSpan
from opentelemetry.sdk.trace.export import SpanExportResult
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from opentelemetry.sdk.util.instrumentation import InstrumentationScope
from opentelemetry.trace import Status, StatusCode

from dispytchr.adapters.outbound.telemetry.redaction import (
    DENIED_ATTRIBUTES,
    RedactingLogExporter,
    RedactingSpanExporter,
    stack_frames,
)

EMAIL = "alice@example.com"
KEPT = {"http.route": "/sources/{source_id}/requests", "dispytchr.action.name": "send-welcome"}
DENIED = {
    **dict.fromkeys(DENIED_ATTRIBUTES, "203.0.113.7"),
    "http.request.header.x_forwarded_for": ("203.0.113.7",),
    "http.response.header.set_cookie": ("secret",),
}


class StoredEmailError(Exception):
    pass


def stacktrace_quoting_the_email() -> str:
    """A database-like error whose message and cause both quote the email."""
    try:
        try:
            raise ValueError(f"duplicate key\nDETAIL:  Key (email)=({EMAIL}) already exists.")
        except ValueError as cause:
            raise StoredEmailError(f"[parameters: {{'email': '{EMAIL}'}}]") from cause
    except StoredEmailError as error:
        return "".join(traceback.format_exception(error))


def span(scope: str = "opentelemetry.instrumentation.sqlalchemy") -> ReadableSpan:
    return ReadableSpan(
        name="INSERT",
        attributes={**KEPT, **DENIED},
        events=[
            Event(
                "exception",
                {
                    "exception.type": "StoredEmailError",
                    "exception.message": EMAIL,
                    "exception.stacktrace": stacktrace_quoting_the_email(),
                },
            )
        ],
        status=Status(StatusCode.ERROR, f"duplicate key {EMAIL}"),
        instrumentation_scope=InstrumentationScope(scope),
    )


def exported_span(original: ReadableSpan) -> ReadableSpan:
    memory = InMemorySpanExporter()
    RedactingSpanExporter(memory).export([original])
    [exported] = memory.get_finished_spans()
    return exported


def test_frames_are_kept_without_any_message() -> None:
    frames = stack_frames(stacktrace_quoting_the_email())

    assert EMAIL not in frames
    assert all(line.startswith("  ") for line in frames.splitlines())
    assert frames.count('  File "') == 2
    assert "raise StoredEmailError" in frames


@pytest.mark.parametrize(
    "stacktrace",
    [
        "",
        "ValueError: alice@example.com\n",
        "Traceback (most recent call last):\n"
        '  File "x.py", line 1, in <module>\n'
        "    raise Boom()\n"
        "Boom: 1 validation error\n"
        "  email\n"
        "    Input should be valid, input_value='alice@example.com'\n",
    ],
)
def test_message_lines_are_dropped_even_when_indented(stacktrace: str) -> None:
    assert EMAIL not in stack_frames(stacktrace)


def test_span_attributes_are_redacted() -> None:
    exported = exported_span(span())

    assert dict(exported.attributes or {}) == KEPT


def test_span_events_lose_the_exception_message_but_keep_its_type_and_frames() -> None:
    [event] = exported_span(span()).events

    attributes = dict(event.attributes or {})
    assert "exception.message" not in attributes
    assert attributes["exception.type"] == "StoredEmailError"
    assert '  File "' in str(attributes["exception.stacktrace"])
    assert EMAIL not in str(attributes)


def test_library_span_status_keeps_the_error_without_its_description() -> None:
    status = exported_span(span()).status

    assert status.status_code is StatusCode.ERROR
    assert status.description is None


def test_dispytchr_span_status_keeps_its_summary() -> None:
    original = span(scope="dispytchr")
    original._status = Status(StatusCode.ERROR, "smtp connection refused")

    assert exported_span(original).status.description == "smtp connection refused"


def test_redacted_span_keeps_its_identity() -> None:
    original = span()

    exported = exported_span(original)

    assert (exported.name, exported.context, exported.kind) == (
        original.name,
        original.context,
        original.kind,
    )


def test_log_record_is_redacted() -> None:
    try:
        raise StoredEmailError(EMAIL)
    except StoredEmailError as error:
        record = LogRecord(
            body="unhandled error",
            attributes={
                **KEPT,
                **DENIED,
                "exception.type": "StoredEmailError",
                "exception.stacktrace": stacktrace_quoting_the_email(),
            },
            exception=error,
        )
    memory = InMemoryLogRecordExporter()  # type: ignore[no-untyped-call]

    RedactingLogExporter(memory).export(
        [ReadableLogRecord(log_record=record, resource=Resource.create())]
    )

    [exported] = memory.get_finished_logs()
    attributes = dict(exported.log_record.attributes or {})
    assert set(attributes) == {*KEPT, "exception.type", "exception.stacktrace"}
    assert exported.log_record.exception is None
    assert exported.log_record.body == "unhandled error"
    assert EMAIL not in exported.to_json()
    assert DENIED.keys() <= dict(record.attributes or {}).keys(), "the original is unchanged"


def test_exporters_delegate_flush_and_shutdown() -> None:
    spans = InMemorySpanExporter()
    logs = InMemoryLogRecordExporter()  # type: ignore[no-untyped-call]
    span_exporter, log_exporter = RedactingSpanExporter(spans), RedactingLogExporter(logs)

    assert span_exporter.force_flush() is True
    assert log_exporter.force_flush() is True
    span_exporter.shutdown()
    log_exporter.shutdown()

    assert span_exporter.export([span()]) is SpanExportResult.FAILURE
    assert log_exporter.export([]) is LogRecordExportResult.FAILURE
