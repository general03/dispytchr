import logging
import sys

import pytest

from dispytchr.adapters.outbound.telemetry.key_value_formatter import KeyValueFormatter
from dispytchr.adapters.outbound.telemetry.setup import Telemetry
from tests.unit.in_memory_telemetry import InMemoryTelemetry

LOGGER = logging.getLogger("dispytchr.test")


def own_handlers() -> list[str | None]:
    return [h.name for h in logging.getLogger("dispytchr").handlers]


def test_logging_writes_key_values_to_standard_error(capsys: pytest.CaptureFixture[str]) -> None:
    Telemetry.disabled().configure_logging()

    LOGGER.info("request captured", extra={"request_id": "r-1", "source_id": "example-signup"})
    LOGGER.debug("not shown")

    line = capsys.readouterr().err.strip()
    assert line.startswith("time=")
    assert line.endswith(
        'level=INFO logger=dispytchr.test message="request captured" '
        "request_id=r-1 source_id=example-signup"
    )


def test_logging_twice_keeps_one_handler_of_each_kind() -> None:
    Telemetry.disabled().configure_logging()
    memory = InMemoryTelemetry.new()

    memory.telemetry.configure_logging()
    memory.telemetry.configure_logging()

    assert own_handlers() == ["dispytchr.stderr", "dispytchr.export"]


def test_dispytchr_records_do_not_reach_the_root_handlers(
    caplog: pytest.LogCaptureFixture,
) -> None:
    Telemetry.disabled().configure_logging()

    LOGGER.info("request captured")

    assert caplog.records == []


def test_no_export_handler_without_export() -> None:
    InMemoryTelemetry.new().telemetry.configure_logging()

    Telemetry.disabled().configure_logging()

    assert own_handlers() == ["dispytchr.stderr"]


def test_exported_record_is_linked_to_the_current_trace(
    capsys: pytest.CaptureFixture[str],
) -> None:
    memory = InMemoryTelemetry.new()
    memory.telemetry.configure_logging()
    tracer = memory.telemetry.tracer_provider.get_tracer("test")

    with tracer.start_as_current_span("request") as span:
        LOGGER.info("request captured", extra={"request_id": "r-1"})

    [record] = memory.logs()
    trace_id = span.get_span_context().trace_id
    assert record.log_record.trace_id == trace_id
    assert record.log_record.body == "request captured"
    assert dict(record.log_record.attributes or {})["request_id"] == "r-1"
    assert f"trace_id={trace_id:032x}" in capsys.readouterr().err


def test_exception_message_is_not_written() -> None:
    try:
        raise ValueError("alice@example.com")
    except ValueError:
        record = LOGGER.makeRecord(
            LOGGER.name, logging.ERROR, "f.py", 1, "failed", (), exc_info=sys.exc_info()
        )

    assert "alice@example.com" not in KeyValueFormatter().format(record)


@pytest.mark.parametrize(
    ("value", "written"),
    [
        ("plain", "plain"),
        ("two words", '"two words"'),
        ('say "hi"', '"say \\"hi\\""'),
        ("a=b", '"a=b"'),
        ("line\nbreak", '"line\\nbreak"'),
        ("", '""'),
    ],
)
def test_values_are_quoted_when_needed(value: str, written: str) -> None:
    record = LOGGER.makeRecord(
        LOGGER.name, logging.INFO, "f.py", 1, "m", (), None, extra={"field": value}
    )

    assert KeyValueFormatter().format(record).endswith(f"field={written}")
