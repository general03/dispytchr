"""Remove personal data from spans and log records before they leave the process.

The instrumentation libraries record client addresses, headers and exception messages
by default. A message can quote stored data, such as a database error that repeats an
email, so it is never exported.
"""

import copy
import dataclasses
from collections.abc import Sequence

from opentelemetry.sdk._logs import ReadableLogRecord
from opentelemetry.sdk._logs.export import LogRecordExporter, LogRecordExportResult
from opentelemetry.sdk.trace import Event, ReadableSpan
from opentelemetry.sdk.trace.export import SpanExporter, SpanExportResult
from opentelemetry.trace import Status
from opentelemetry.util.types import Attributes, AttributeValue

from dispytchr.adapters.outbound.telemetry.names import SCOPE

DENIED_ATTRIBUTES = frozenset(
    {
        "client.address",
        "client.port",
        "network.peer.address",
        "network.peer.port",
        "net.peer.ip",
        "net.sock.peer.addr",
        "http.client_ip",
        "user_agent.original",
        "url.query",
        # Old HTTP conventions, reported with `OTEL_SEMCONV_STABILITY_OPT_IN=http/dup`.
        "http.user_agent",
        "http.url",
        "http.target",
        "exception.message",
    }
)
DENIED_PREFIXES = ("http.request.header.", "http.response.header.")
STACKTRACE = "exception.stacktrace"

_FRAME_START = "  File "
_FRAME_BODY = "    "


def redacted_attributes(attributes: Attributes) -> dict[str, AttributeValue]:
    """The attributes without the denied ones, and with only the frames of a stack trace."""
    kept = {key: value for key, value in (attributes or {}).items() if _allowed(key)}
    stacktrace = kept.get(STACKTRACE)
    if isinstance(stacktrace, str):
        kept[STACKTRACE] = stack_frames(stacktrace)
    return kept


def stack_frames(stacktrace: str) -> str:
    """Keep the `File ...` lines of a formatted traceback and the code lines under them.

    Every other line holds an exception message, of the error or of one of its causes.
    """
    kept: list[str] = []
    in_frame = False
    for line in stacktrace.splitlines(keepends=True):
        if line.startswith(_FRAME_START):
            in_frame = True
        elif not (in_frame and line.startswith(_FRAME_BODY)):
            in_frame = False
            continue
        kept.append(line)
    return "".join(kept)


def _allowed(key: str) -> bool:
    return key not in DENIED_ATTRIBUTES and not key.startswith(DENIED_PREFIXES)


class RedactingSpanExporter(SpanExporter):
    """Exports copies of the spans without personal data."""

    def __init__(self, exporter: SpanExporter) -> None:
        self._exporter = exporter

    def export(self, spans: Sequence[ReadableSpan]) -> SpanExportResult:
        return self._exporter.export([self._redacted(span) for span in spans])

    def shutdown(self) -> None:
        self._exporter.shutdown()

    def force_flush(self, timeout_millis: int = 30000) -> bool:
        return self._exporter.force_flush(timeout_millis)

    @classmethod
    def _redacted(cls, span: ReadableSpan) -> ReadableSpan:
        return ReadableSpan(
            name=span.name,
            context=span.context,
            parent=span.parent,
            resource=span.resource,
            attributes=redacted_attributes(span.attributes),
            events=[cls._redacted_event(event) for event in span.events],
            links=span.links,
            kind=span.kind,
            status=cls._status(span),
            start_time=span.start_time,
            end_time=span.end_time,
            instrumentation_scope=span.instrumentation_scope,
        )

    @staticmethod
    def _redacted_event(event: Event) -> Event:
        return Event(event.name, redacted_attributes(event.attributes), event.timestamp)

    @staticmethod
    def _status(span: ReadableSpan) -> Status:
        # Libraries put the exception message in the description (e.g. SQLAlchemy); our
        # own spans put a fixed summary there.
        scope = span.instrumentation_scope
        if scope is not None and scope.name == SCOPE:
            return span.status
        return Status(span.status.status_code)


class RedactingLogExporter(LogRecordExporter):
    """Exports copies of the log records without personal data."""

    def __init__(self, exporter: LogRecordExporter) -> None:
        self._exporter = exporter

    def export(self, batch: Sequence[ReadableLogRecord]) -> LogRecordExportResult:
        return self._exporter.export([self._redacted(record) for record in batch])

    def shutdown(self) -> None:
        self._exporter.shutdown()  # type: ignore[no-untyped-call]  # untyped in the SDK

    def force_flush(self, timeout_millis: int = 30000) -> bool:
        return self._exporter.force_flush(timeout_millis)

    @staticmethod
    def _redacted(record: ReadableLogRecord) -> ReadableLogRecord:
        log_record = copy.copy(record.log_record)
        log_record.attributes = redacted_attributes(record.log_record.attributes)
        log_record.exception = None
        return dataclasses.replace(record, log_record=log_record)
