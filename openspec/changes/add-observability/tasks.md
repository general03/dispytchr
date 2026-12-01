## 1. Dependencies

- [x] 1.1 Add `opentelemetry-sdk`, `opentelemetry-exporter-otlp-proto-http`, `opentelemetry-instrumentation-fastapi` and `opentelemetry-instrumentation-sqlalchemy` to `pyproject.toml` (instrumentations pinned to their minor version) with `uv add`; verify `uv sync` succeeds and `make check` stays green

## 2. Application

- [x] 2.1 Outbound port `CaptureObserver` (`request_captured(request)`, `action_attempted(source_id, attempt)`) in `application/ports/outbound/`, and a `FakeCaptureObserver` in `tests/unit/fakes.py` that records the calls; verify mypy strict passes
- [x] 2.2 `CaptureRequest` takes the observer and calls it after the request commit and after each attempt is recorded; unit tests: capture reported once, `succeeded`/`failed`/`skipped` reported with the source, honeypot never reaches the use case, nothing reported when storage fails

## 3. Telemetry adapter (`adapters/outbound/telemetry/`)

- [x] 3.1 `Telemetry` setup: SDK providers with OTLP HTTP exporters when export is on, API no-op providers when off, `Resource` with default service name `dispytchr`, HTTP metrics `View` keeping only route, method and status code; unit tests with in-memory exporters (service name default and `OTEL_SERVICE_NAME`, no-op when off)
- [x] 3.2 `RedactingSpanExporter` and `RedactingLogExporter` (deny-list of D5, exception message and last stack trace line removed, frames kept); unit tests on spans and log records that carry each denied attribute and an exception quoting an email
- [x] 3.3 `OtelCaptureObserver`: `dispytchr.requests.captured` and `dispytchr.action.attempts` counters, `info` record per capture, `info`/`warning` record per attempt with `request_id`, `source_id`, `action_name`, `outcome`, `error_summary`; unit tests with `InMemoryMetricReader` and `caplog`
- [x] 3.4 `InstrumentedActionDispatcher` (span `action <name>`, `dispytchr.action.duration`, error status on `ActionFailed`, re-raised) and `InstrumentedEmailSender` (span `email send`, error status on `EmailNotSent`, re-raised); unit tests with fakes and `InMemorySpanExporter`
- [x] 3.5 Logging setup of the `dispytchr` logger: `INFO`, `key=value` on standard error, OpenTelemetry `LoggingHandler` added when export is on, idempotent when called twice; unit tests (one handler after two calls, record linked to the current trace id)

## 4. HTTP inbound adapter

- [x] 4.1 `instrument_app(app, tracer_provider, meter_provider)` with `/health` excluded; integration test on `create_app(fakes)` with in-memory exporters: request span named after the route template with its status code, no span for `/health`, `http.server.request.duration` recorded for `201`, `429` and `503`
- [x] 4.2 `UnhandledErrorMiddleware` inside CORS: plain `500 Internal Server Error`, `error` record with exception type, frames and trace id, no message, not re-raised; integration test with a use case that raises an error quoting an email

- [x] 4.3 `application started` record from `bootstrap()` (source ids, SMTP server, security, telemetry export; no address, username or password) and `email accepted` record from `SmtpEmailSender` (SMTP server, no recipient); unit test in `test_package.py` and integration test against Mailpit

## 5. Wiring and server

- [x] 5.1 `Settings.telemetry_export` (`OTEL_EXPORTER_OTLP_ENDPOINT` set and `OTEL_SDK_DISABLED` not `true`); unit tests in `test_settings.py` for unset, set, and disabled
- [x] 5.2 `bootstrap.py` builds `Telemetry`, sets up logging, instruments the engine, wraps the dispatcher and the sender, passes the observer to `CaptureRequest`, and returns the tracer and meter providers on `Application`; `asgi.py` calls `instrument_app`; `tests/unit/test_package.py` still bootstraps twice in a row and `tests/architecture` passes unchanged
- [x] 5.3 `make dev` and `make run` call `uvicorn` with `--no-access-log` (`--reload` for `dev`); verify by running `make dev`, submitting with curl and checking that standard error holds no client IP

## 6. Documentation

- [x] 6.1 ADR `docs/adr/0004-opentelemetry-observability.md` (D3, D4, D5); `docs/architecture.md` (port `CaptureObserver`, telemetry adapter, flow, the `OTEL_*` exception to the settings rule); verify the links from the README and architecture doc resolve
- [x] 6.2 README: an "Observability" section (variables, telemetry names, example for a self-hosted SigNoz on `http://localhost:4318` and for SigNoz Cloud with `OTEL_EXPORTER_OTLP_HEADERS=signoz-ingestion-key=...`, gRPC not supported, `--no-access-log` for custom commands); `CHANGELOG.md` under `## [Unreleased]`; `CLAUDE.md` (layer table and the logging improvement removed from the list)

## 7. Verification

- [x] 7.1 End-to-end personal data test: one submission through the instrumented app with in-memory exporters, sent from a known IP through `X-Forwarded-For`, for a known email, plus a forced database error quoting that email; assert neither the IP nor the email appears in any serialized span, metric or log record
- [x] 7.2 Manual check against a real OTLP backend (SigNoz or a local OpenTelemetry Collector with the `debug` exporter): trace, metrics and logs received and linked by trace id; nothing sent without `OTEL_EXPORTER_OTLP_ENDPOINT`; submissions still answered when the backend is down
- [x] 7.3 `make check` green (ruff, ruff format, mypy strict, pytest with coverage)
