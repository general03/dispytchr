import os

from fastapi import FastAPI
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from opentelemetry.metrics import MeterProvider
from opentelemetry.trace import TracerProvider

HEALTH_URL = r"^[a-z]+://[^/]*/health$"
"""Matched against `scheme://host/path`: only the health check, not a source named `health`."""
SEMCONV_OPT_IN = "OTEL_SEMCONV_STABILITY_OPT_IN"
STABLE_HTTP_MODES = frozenset({"http", "http/dup"})


def instrument_app(
    app: FastAPI, tracer_provider: TracerProvider, meter_provider: MeterProvider
) -> None:
    """Trace each request, named after its route, and measure its duration.

    Call it before the first request. The HTTP metrics use the stable names
    (`http.server.request.duration`).
    """
    _use_stable_http_conventions()
    FastAPIInstrumentor.instrument_app(
        app,
        tracer_provider=tracer_provider,
        meter_provider=meter_provider,
        excluded_urls=HEALTH_URL,
        exclude_spans=["receive", "send"],
    )


def _use_stable_http_conventions() -> None:
    """Add `http` to `OTEL_SEMCONV_STABILITY_OPT_IN` unless it holds `http` or `http/dup`.

    Without it, the instrumentations report `http.server.duration` in ms with `http.method`,
    instead of `http.server.request.duration` in s with `http.request.method`. They read
    the variable once, at the first instrumentation, so this runs just before it.
    Example: unset -> `http`, `database` -> `database,http`, `http/dup` kept.
    """
    # Copy of `Telemetry._use_stable_http_conventions`: either may run first, and an inbound
    # adapter cannot import an outbound one.
    modes = {m.strip() for m in os.environ.get(SEMCONV_OPT_IN, "").split(",") if m.strip()}
    if not modes & STABLE_HTTP_MODES:
        os.environ[SEMCONV_OPT_IN] = ",".join(sorted({*modes, "http"}))
