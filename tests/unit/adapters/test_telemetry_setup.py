import os
from typing import cast

import pytest
from opentelemetry.sdk._logs import LoggerProvider as SdkLoggerProvider
from opentelemetry.sdk.metrics import MeterProvider as SdkMeterProvider
from opentelemetry.sdk.resources import SERVICE_NAME
from opentelemetry.sdk.trace import TracerProvider as SdkTracerProvider
from sqlalchemy import create_engine

from dispytchr.adapters.outbound.telemetry.setup import Telemetry
from tests.unit.in_memory_telemetry import InMemoryTelemetry


@pytest.fixture(autouse=True)
def no_resource_variables(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("OTEL_SERVICE_NAME", raising=False)
    monkeypatch.delenv("OTEL_RESOURCE_ATTRIBUTES", raising=False)


def service_name_of_a_span(memory: InMemoryTelemetry) -> object:
    with memory.telemetry.tracer_provider.get_tracer("test").start_as_current_span("work"):
        pass
    return memory.span("work").resource.attributes[SERVICE_NAME]


def test_service_name_defaults_to_dispytchr() -> None:
    assert service_name_of_a_span(InMemoryTelemetry.new()) == "dispytchr"


def test_service_name_from_the_standard_variable(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OTEL_SERVICE_NAME", "dispytchr-staging")

    assert service_name_of_a_span(InMemoryTelemetry.new()) == "dispytchr-staging"


def test_service_name_from_resource_attributes(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OTEL_RESOURCE_ATTRIBUTES", "service.name=forms,deployment.environment=prod")

    assert service_name_of_a_span(InMemoryTelemetry.new()) == "forms"


@pytest.mark.parametrize(
    ("before", "after"),
    [
        (None, "http"),
        ("", "http"),
        ("database", "database,http"),
        ("http", "http"),
        ("http/dup", "http/dup"),
        ("database, http/dup", "database, http/dup"),
    ],
)
def test_engine_instrumentation_asks_for_stable_http_conventions(
    monkeypatch: pytest.MonkeyPatch, before: str | None, after: str
) -> None:
    if before is None:
        monkeypatch.delenv("OTEL_SEMCONV_STABILITY_OPT_IN", raising=False)
    else:
        monkeypatch.setenv("OTEL_SEMCONV_STABILITY_OPT_IN", before)

    Telemetry.disabled().instrument_engine(create_engine("sqlite://"))

    assert os.environ["OTEL_SEMCONV_STABILITY_OPT_IN"] == after


def test_otlp_telemetry_uses_sdk_providers(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OTEL_EXPORTER_OTLP_ENDPOINT", "http://127.0.0.1:9")

    telemetry = Telemetry.otlp()

    providers = (telemetry.tracer_provider, telemetry.meter_provider, telemetry.logger_provider)
    try:
        assert telemetry.exports is True
        assert [type(p) for p in providers] == [
            SdkTracerProvider,
            SdkMeterProvider,
            SdkLoggerProvider,
        ]
    finally:
        for provider in providers:
            cast(SdkTracerProvider | SdkMeterProvider | SdkLoggerProvider, provider).shutdown()


def test_disabled_telemetry_records_nothing() -> None:
    telemetry = Telemetry.disabled()

    span = telemetry.tracer_provider.get_tracer("test").start_span("work")
    telemetry.meter_provider.get_meter("test").create_counter("count").add(1)

    assert telemetry.exports is False
    assert span.is_recording() is False
    assert span.get_span_context().is_valid is False


def test_http_server_metrics_keep_only_route_method_and_status() -> None:
    memory = InMemoryTelemetry.new()
    histogram = memory.telemetry.meter_provider.get_meter("test").create_histogram(
        "http.server.request.duration"
    )

    histogram.record(
        0.1,
        {
            "http.route": "/sources/{source_id}/requests",
            "http.request.method": "POST",
            "http.response.status_code": 201,
            "client.address": "203.0.113.7",
            "server.address": "api.example",
            "url.scheme": "https",
        },
    )

    assert memory.metric_points("http.server.request.duration") == [
        {
            "http.route": "/sources/{source_id}/requests",
            "http.request.method": "POST",
            "http.response.status_code": 201,
            "value": 1,
        }
    ]


def test_other_metrics_keep_their_attributes() -> None:
    memory = InMemoryTelemetry.new()
    counter = memory.telemetry.meter_provider.get_meter("test").create_counter("dispytchr.x")

    counter.add(1, {"dispytchr.source.id": "example-signup"})

    assert memory.metric_points("dispytchr.x") == [
        {"dispytchr.source.id": "example-signup", "value": 1}
    ]


def test_old_http_server_metrics_keep_only_route_method_and_status() -> None:
    memory = InMemoryTelemetry.new()
    histogram = memory.telemetry.meter_provider.get_meter("test").create_histogram(
        "http.server.duration"
    )

    histogram.record(
        100,
        {
            "http.route": "/sources/{source_id}/requests",
            "http.method": "POST",
            "http.status_code": 201,
            "net.peer.ip": "203.0.113.7",
            "http.target": "/sources/example-signup/requests?email=alice@example.com",
        },
    )

    assert memory.metric_points("http.server.duration") == [
        {
            "http.route": "/sources/{source_id}/requests",
            "http.method": "POST",
            "http.status_code": 201,
            "value": 1,
        }
    ]
