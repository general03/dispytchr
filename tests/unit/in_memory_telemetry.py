"""Telemetry that keeps what it exports in memory, for tests."""

from dataclasses import dataclass
from typing import Self, cast

from opentelemetry.sdk._logs import LoggerProvider, ReadableLogRecord
from opentelemetry.sdk._logs.export import InMemoryLogRecordExporter
from opentelemetry.sdk.metrics.export import (
    ExponentialHistogramDataPoint,
    HistogramDataPoint,
    InMemoryMetricReader,
)
from opentelemetry.sdk.trace import ReadableSpan, TracerProvider
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from dispytchr.adapters.outbound.telemetry.setup import Telemetry


@dataclass
class InMemoryTelemetry:
    telemetry: Telemetry
    span_exporter: InMemorySpanExporter
    metric_reader: InMemoryMetricReader
    log_exporter: InMemoryLogRecordExporter

    @classmethod
    def new(cls) -> Self:
        spans, metrics, logs = (
            InMemorySpanExporter(),
            InMemoryMetricReader(),
            InMemoryLogRecordExporter(),  # type: ignore[no-untyped-call]
        )
        return cls(Telemetry.exporting_to(spans, metrics, logs), spans, metrics, logs)

    def spans(self) -> tuple[ReadableSpan, ...]:
        cast(TracerProvider, self.telemetry.tracer_provider).force_flush()
        return self.span_exporter.get_finished_spans()

    def span(self, name: str) -> ReadableSpan:
        [span] = [s for s in self.spans() if s.name == name]
        return span

    def logs(self) -> tuple[ReadableLogRecord, ...]:
        cast(LoggerProvider, self.telemetry.logger_provider).force_flush()
        return self.log_exporter.get_finished_logs()

    def metric_points(self, name: str) -> list[dict[str, object]]:
        """Attributes and value (sum, or count for a histogram) of each point of the metric."""
        data = self.metric_reader.get_metrics_data()
        if data is None:
            return []
        return [
            {
                **dict(point.attributes or {}),
                "value": (
                    point.count
                    if isinstance(point, HistogramDataPoint | ExponentialHistogramDataPoint)
                    else point.value
                ),
            }
            for resource_metrics in data.resource_metrics
            for scope_metrics in resource_metrics.scope_metrics
            for metric in scope_metrics.metrics
            if metric.name == name
            for point in metric.data.data_points
        ]

    def serialized(self) -> str:
        """Every span, log record and metric recorded so far, as JSON text."""
        # Metrics are cumulative: the last collection holds every point.
        data = self.metric_reader.get_metrics_data()
        return "\n".join(
            [
                *(span.to_json() for span in self.spans()),
                *(record.to_json() for record in self.logs()),
                data.to_json() if data else "",
            ]
        )
