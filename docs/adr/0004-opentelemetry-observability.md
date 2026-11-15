# ADR 0004 — Observability with OpenTelemetry, opt-in and without personal data

- **Status:** accepted
- **Date:** 2026-11-13

## Context

dispytchr recorded nothing about how it runs: a 500, a failed email or a slow SMTP server
stayed invisible. Whoever runs it needs traces, metrics and logs in their own backend
(SigNoz, Grafana, Jaeger...). Three constraints shape the solution:

- the domain and application layers are stdlib-only (ADR 0001), and `bootstrap()` must
  stay callable many times (the tests do);
- the repository is generic: nothing specific to one backend;
- dispytchr stores emails and must never log an IP address; the instrumentation libraries
  record client addresses, headers and exception messages by default.

## Decision

- **OpenTelemetry**, exported over **OTLP/HTTP** (`opentelemetry-sdk`,
  `opentelemetry-exporter-otlp-proto-http`), with the FastAPI, SQLAlchemy and logging
  instrumentations. HTTP rather than gRPC avoids `grpcio` and its native wheels.
- **No global state.** `adapters/outbound/telemetry/setup.py` builds a `Telemetry` object
  (tracer, meter and logger providers). The composition root passes its providers
  explicitly to each instrumented object, to the SQLAlchemy `EngineTracer` of the engine
  and to `instrument_app`. Neither the global setters nor the `opentelemetry-instrument`
  launcher are used. Tests build a `Telemetry` with in-memory exporters.
- **Opt-in, configured by the standard variables.** Export is on only when
  `OTEL_EXPORTER_OTLP_ENDPOINT` is set and `OTEL_SDK_DISABLED` is not `true`; this is the
  only thing `settings.py` reads about it. The SDK reads every other `OTEL_*` variable
  (headers, service name, sampling...). This is the one exception to "configuration is
  read by `settings.py` only": the `OTEL_*` variables are a standard shared by every
  backend's setup guide. With export off, the providers are the no-op providers of the
  OpenTelemetry API, and logs still go to standard error.
- **Personal data removed in dispytchr itself**, not in a collector:
  - `RedactingSpanExporter` and `RedactingLogExporter` wrap the exporters and drop client
    address attributes, the user agent, the query string, every captured header and
    `exception.message`. They keep only the frames of `exception.stacktrace`, and drop the
    status description of spans that dispytchr did not create (SQLAlchemy puts the
    database error message there).
  - An OpenTelemetry `View` keeps only `http.route`, `http.request.method` and
    `http.response.status_code` on the HTTP server metrics.
  - The SQL spans carry the statement with placeholders, never the bound values.
  - A test sends a known IP and email through the instrumented app and asserts that
    neither appears in any exported span, metric or log record. A library upgrade that
    adds a leaking attribute fails it.

## Alternatives

- **Global providers or the `opentelemetry-instrument` launcher**: a global can be set
  once per process, which breaks repeated `bootstrap()` calls and in-memory tests; the
  launcher also hides the setup from the code.
- **`DISPYTCHR_OTEL_*` variables**: non-standard; every backend documents `OTEL_*`.
- **Always export**: sends to `localhost:4318` by default and logs connection errors on
  every instance without a backend.
- **Redaction with a `server_request_hook` or a `SpanProcessor`**: the hook runs after the
  attributes are set, and `on_end` receives a read-only span.
- **An allow-list of span attributes**: safer, but drops useful attributes that future
  instrumentations add. The deny-list plus the end-to-end test is enough at this size.
- **Redaction in an OpenTelemetry Collector**: depends on each user's setup and is easy to
  forget.

## Consequences

- Five runtime dependencies; the three instrumentations are still beta (`0.x`) and pinned
  to a minor version.
- The HTTP metrics use the stable semantic conventions (`http.server.request.duration`):
  `instrument_app` and `Telemetry.instrument_engine` add `http` to
  `OTEL_SEMCONV_STABILITY_OPT_IN` unless it already holds `http` or `http/dup`, because the
  instrumentations read it once per process, at their first use. The old HTTP attribute
  names that `http/dup` also reports are on the deny-list and in the metrics `View`.
- The `dispytchr` logger does not propagate to the root logger: a host's own handler would
  print each record again, in a format that may write exception messages.
- A per-signal endpoint (`OTEL_EXPORTER_OTLP_TRACES_ENDPOINT`...) without
  `OTEL_EXPORTER_OTLP_ENDPOINT` stops the application at start-up instead of exporting
  nothing silently.
- The deny-list must follow the instrumentation libraries; the end-to-end test says when.
- The server runs with `--no-access-log`: the request span and
  `http.server.request.duration` replace the access log, which wrote the client IP.
