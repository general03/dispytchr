## Why

dispytchr records nothing about how it runs. A 500, a failed email or a slow SMTP server
in production stays invisible until a visitor complains. Whoever runs dispytchr needs
traces, metrics and logs in their observability backend (SigNoz, Grafana, Jaeger...) to
see what breaks and why.

## What Changes

- **Traces**: one trace per HTTP request, with child spans for SQL queries, each action
  run and each email send. `/health` is not traced.
- **Metrics**: captured requests per source, action attempts per source, action and
  outcome (`succeeded`, `failed`, `skipped`), action duration, and HTTP request duration
  per route and status code (which counts the `429` and `503` answers).
- **Logs**: one record per capture, per action attempt and per unhandled error, linked to
  the trace of the request. Logs always go to standard error, and also to the backend when
  export is on.
- **Export** over OTLP (HTTP/protobuf), configured only with the standard OpenTelemetry
  variables (`OTEL_EXPORTER_OTLP_ENDPOINT`, `OTEL_EXPORTER_OTLP_HEADERS`,
  `OTEL_SERVICE_NAME`...). Nothing is exported unless `OTEL_EXPORTER_OTLP_ENDPOINT` is set.
  The repository holds nothing specific to one backend; the README shows how to point it to
  SigNoz.
- **No personal data in telemetry**: no IP address, email address, request body or
  exception message in any span, metric or log, whatever the instrumentation library
  records by default.
- `make dev` and `make run` turn off the server access log, which today writes the client
  IP to standard error.

## Capabilities

### New Capabilities

- `observability`: what dispytchr reports about its own operation (traces, metrics, logs),
  when it exports them, and the personal data it must never report.

### Modified Capabilities

None. The HTTP contract, stored data and actions do not change.

## Impact

- **Layers**:
  - application: `CaptureRequest` reports each capture and each action attempt to a new
    outbound port.
  - outbound adapters: new `adapters/outbound/telemetry/` (OpenTelemetry setup, metrics and
    logs adapter, tracing decorators around `ActionDispatcher` and `EmailSender`, redaction
    of exported data).
  - inbound HTTP adapter: FastAPI instrumentation, and logging of unhandled errors.
  - composition root: `bootstrap.py` and `asgi.py` set up telemetry and wrap the
    dispatcher and the sender; `settings.py` reads whether export is on.
  - domain: unchanged.
- **New port**: `CaptureObserver` (outbound): told about each captured request and each
  action attempt.
- **New runtime dependencies**:
  - `opentelemetry-sdk`: the reference SDK (providers, batching, sampling).
  - `opentelemetry-exporter-otlp-proto-http`: the OTLP export that SigNoz and the other
    backends accept. HTTP rather than gRPC avoids `grpcio`, a large native dependency.
  - `opentelemetry-instrumentation-fastapi` and `opentelemetry-instrumentation-sqlalchemy`:
    request and query spans plus HTTP metrics, without writing them by hand.
  - `opentelemetry-instrumentation-logging`: the `LoggingHandler` that sends log records to
    the backend (the one in `opentelemetry-sdk` is deprecated since 1.4x).
  - The three instrumentations are still beta (`0.x`), so they are pinned to a minor
    version.
- **GDPR**:
  - This change sends operational data to a third-party backend chosen by whoever runs
    dispytchr. That data holds identifiers only (request id, source id, action name),
    never an address, an email, a request body or an exception message, so it is not
    personal data.
  - IP addresses: the FastAPI instrumentation records `client.address` by default; it is
    removed before export. The uvicorn access log, which today writes the client IP to
    standard error, is turned off. This brings the running server in line with the rule
    that an IP is never logged.
  - SQL spans carry the statement with its placeholders, never the bound values.
- **Out of scope**:
  - A local SigNoz or OpenTelemetry Collector in the `Makefile`: SigNoz needs ClickHouse
    and several services, and the tests use in-memory exporters instead.
  - Alerts and dashboards (configured in the backend).
  - Sampling settings beyond the standard `OTEL_TRACES_SAMPLER` variables.
  - A per-source rate-limit counter: the `429` count per route comes from the HTTP
    metrics.
