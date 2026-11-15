"""Tracer, meter and logger providers, passed explicitly: no global OpenTelemetry state."""

import logging
import os
import sys
from dataclasses import dataclass
from typing import Self

from opentelemetry._logs import LoggerProvider, NoOpLoggerProvider
from opentelemetry.exporter.otlp.proto.http._log_exporter import OTLPLogExporter
from opentelemetry.exporter.otlp.proto.http.metric_exporter import OTLPMetricExporter
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.instrumentation.logging.handler import LoggingHandler
from opentelemetry.instrumentation.sqlalchemy.engine import EngineTracer
from opentelemetry.metrics import MeterProvider, NoOpMeterProvider
from opentelemetry.sdk._logs import LoggerProvider as SdkLoggerProvider
from opentelemetry.sdk._logs.export import BatchLogRecordProcessor, LogRecordExporter
from opentelemetry.sdk.metrics import MeterProvider as SdkMeterProvider
from opentelemetry.sdk.metrics.export import MetricReader, PeriodicExportingMetricReader
from opentelemetry.sdk.metrics.view import View
from opentelemetry.sdk.resources import SERVICE_NAME, Resource
from opentelemetry.sdk.trace import TracerProvider as SdkTracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor, SpanExporter
from opentelemetry.semconv.metrics import MetricInstruments
from opentelemetry.trace import NoOpTracerProvider, TracerProvider
from sqlalchemy import Engine

from dispytchr.adapters.outbound.telemetry.key_value_formatter import KeyValueFormatter
from dispytchr.adapters.outbound.telemetry.redaction import (
    RedactingLogExporter,
    RedactingSpanExporter,
)

DEFAULT_SERVICE_NAME = "dispytchr"
HTTP_SERVER_METRICS = "http.server.*"
HTTP_SERVER_METRIC_ATTRIBUTES = frozenset(
    {
        "http.route",
        "http.request.method",
        "http.response.status_code",
        # Old names, still reported when `OTEL_SEMCONV_STABILITY_OPT_IN` holds `http/dup`.
        "http.method",
        "http.status_code",
    }
)
SEMCONV_OPT_IN = "OTEL_SEMCONV_STABILITY_OPT_IN"
STABLE_HTTP_MODES = frozenset({"http", "http/dup"})
SQLALCHEMY_SCOPE = "opentelemetry.instrumentation.sqlalchemy"
LOGGER = "dispytchr"
STDERR_HANDLER = "dispytchr.stderr"
EXPORT_HANDLER = "dispytchr.export"


@dataclass(frozen=True, slots=True)
class Telemetry:
    tracer_provider: TracerProvider
    meter_provider: MeterProvider
    logger_provider: LoggerProvider
    exports: bool
    """False when every provider is a no-op: nothing leaves the process."""

    @classmethod
    def disabled(cls) -> Self:
        return cls(NoOpTracerProvider(), NoOpMeterProvider(), NoOpLoggerProvider(), exports=False)

    @classmethod
    def otlp(cls) -> Self:
        """Export over OTLP/HTTP, configured by the standard `OTEL_EXPORTER_OTLP_*` variables."""
        return cls.exporting_to(
            OTLPSpanExporter(),
            PeriodicExportingMetricReader(OTLPMetricExporter()),
            OTLPLogExporter(),
        )

    @classmethod
    def exporting_to(
        cls, spans: SpanExporter, metrics: MetricReader, logs: LogRecordExporter
    ) -> Self:
        """SDK providers that redact spans and logs before handing them to the exporters."""
        resource = cls._resource()
        tracer_provider = SdkTracerProvider(resource=resource)
        tracer_provider.add_span_processor(BatchSpanProcessor(RedactingSpanExporter(spans)))
        meter_provider = SdkMeterProvider(
            resource=resource, metric_readers=[metrics], views=[cls._http_server_view()]
        )
        logger_provider = SdkLoggerProvider(resource=resource)
        logger_provider.add_log_record_processor(
            BatchLogRecordProcessor(RedactingLogExporter(logs))
        )
        return cls(tracer_provider, meter_provider, logger_provider, exports=True)

    def instrument_engine(self, engine: Engine) -> None:
        """Record a span per SQL statement, with its placeholders, never the bound values."""
        # `SQLAlchemyInstrumentor` is a process-wide singleton that patches `create_engine`;
        # `EngineTracer` (untyped) only listens to this engine.
        self._use_stable_http_conventions()
        EngineTracer(  # type: ignore[no-untyped-call]
            self.tracer_provider.get_tracer(SQLALCHEMY_SCOPE),
            engine,
            self.meter_provider.get_meter(SQLALCHEMY_SCOPE).create_up_down_counter(
                MetricInstruments.DB_CLIENT_CONNECTIONS_USAGE, unit="connections"
            ),
        )

    def configure_logging(self) -> None:
        """Log `INFO` and above of the `dispytchr` logger to standard error, and to the
        backend when exporting. Calling it again replaces the handlers it added."""
        logger = logging.getLogger(LOGGER)
        logger.setLevel(logging.INFO)
        # A root handler set by the host would print each record again, in a format that
        # may write exception messages.
        logger.propagate = False
        for handler in [h for h in logger.handlers if h.name in (STDERR_HANDLER, EXPORT_HANDLER)]:
            logger.removeHandler(handler)
        stderr = logging.StreamHandler(sys.stderr)
        stderr.set_name(STDERR_HANDLER)
        stderr.setFormatter(KeyValueFormatter())
        logger.addHandler(stderr)
        if self.exports:
            export = LoggingHandler(logger_provider=self.logger_provider)
            export.set_name(EXPORT_HANDLER)
            logger.addHandler(export)

    @staticmethod
    def _use_stable_http_conventions() -> None:
        """Add `http` to `OTEL_SEMCONV_STABILITY_OPT_IN` unless it holds `http` or `http/dup`.

        Without it, the instrumentations report `http.server.duration` in ms with `http.method`,
        instead of `http.server.request.duration` in s with `http.request.method`. They read
        the variable once, at the first instrumentation, so this runs just before it.
        Example: unset -> `http`, `database` -> `database,http`, `http/dup` kept.
        """
        # Same as in `instrument_app`: either may run first.
        modes = {m.strip() for m in os.environ.get(SEMCONV_OPT_IN, "").split(",") if m.strip()}
        if not modes & STABLE_HTTP_MODES:
            os.environ[SEMCONV_OPT_IN] = ",".join(sorted({*modes, "http"}))

    @staticmethod
    def _resource() -> Resource:
        """Reads `OTEL_SERVICE_NAME` and `OTEL_RESOURCE_ATTRIBUTES`; the service is `dispytchr`
        unless they name it."""
        resource = Resource.create()
        if str(resource.attributes.get(SERVICE_NAME, "")).startswith("unknown_service"):
            return resource.merge(Resource({SERVICE_NAME: DEFAULT_SERVICE_NAME}))
        return resource

    @staticmethod
    def _http_server_view() -> View:
        # The default HTTP attributes include the client address and the server host.
        return View(
            instrument_name=HTTP_SERVER_METRICS, attribute_keys=set(HTTP_SERVER_METRIC_ATTRIBUTES)
        )
