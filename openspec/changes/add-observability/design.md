## Context

- dispytchr has no logging and no telemetry (see proposal.md - Why).
- The domain and application layers are stdlib-only, so OpenTelemetry can only be used in
  adapters and in the composition root.
- Configuration is read by `settings.py` only, from `DISPYTCHR_*` variables.
- `make dev` and `make run` use `fastapi dev` / `fastapi run`, which cannot turn off the
  uvicorn access log. That log writes `IP:port - "POST /sources/... HTTP/1.1" 201`.
- Starlette re-raises an exception sent to a handler registered for `Exception`, so uvicorn
  logs it with its message, which can quote stored data (e.g. a psycopg error that quotes
  the email).

## Goals / Non-Goals

**Goals**

- Report the business events that only the use case knows (capture stored, action
  `skipped`), without OpenTelemetry in the application layer.
- No global OpenTelemetry state: `bootstrap()` stays callable many times (the tests do),
  and each test can inject in-memory exporters.
- Personal data removed in dispytchr itself, not left to a collector setting that a user
  could forget.

**Non-Goals**

- Tracing inside the use case (one span per capture step).
- Trace context propagation to other services: dispytchr calls none over HTTP.
- Logs from third-party libraries other than our own records and unhandled errors.

## Flow

```
asgi.py
  application = bootstrap()                      ── builds Telemetry from settings
  app = create_app(...)
  instrument_app(app, tracer_provider, meter_provider)   inbound http adapter

POST /sources/{source_id}/requests
  OpenTelemetry ASGI middleware (outermost)      ── request span, http.server.request.duration
   └ CORS ─ UnhandledErrorMiddleware ─ body size ─ router
       └ CaptureRequest.execute
           ├ SQL statements                      ── spans from the SQLAlchemy instrumentation
           ├ observer.request_captured(...)      ── CaptureObserver port: counter + log
           └ per action:
               ├ skipped → observer.action_attempted(source, attempt)
               └ run     → InstrumentedActionDispatcher.run   ── "action <name>" span + duration
                             └ EmailActionExecutor.run
                                 └ InstrumentedEmailSender.send ── "email send" span
                                     └ SmtpEmailSender.send
                           observer.action_attempted(source, attempt)

export: BatchSpanProcessor / PeriodicExportingMetricReader / BatchLogRecordProcessor
        → Redacting exporters → OTLP HTTP exporters      (only when export is on)
```

## Decisions

### D1. A `CaptureObserver` outbound port, called by the use case

```python
class CaptureObserver(Protocol):
    def request_captured(self, request: CustomerRequest) -> None: ...
    def action_attempted(self, source_id: SourceId, attempt: ActionAttempt) -> None: ...
```

`CaptureRequest` calls it after the request commit and after each attempt is recorded.
The adapter `OtelCaptureObserver` (`adapters/outbound/telemetry/`) increments the counters
and writes the log records. It works the same whether export is on or off: with export
off, its meter is a no-op and its records still go to standard error.

Alternatives:
- Stdlib `logging` in the use case: allowed (stdlib), but metrics would still need a port,
  and two channels would report the same events.
- Decorators only, around `ActionDispatcher`: they never see a `skipped` attempt, which
  never reaches the dispatcher.
- A decorator around the `CaptureRequestPort`: `CaptureResult` holds only `any_failed`, not
  the outcome of each action.

### D2. Spans of actions and emails come from decorators

`InstrumentedActionDispatcher` and `InstrumentedEmailSender` implement the same ports as
the object they wrap, open a span, mark it as an error with the summary of
`ActionFailed` / `EmailNotSent`, and re-raise. The dispatcher decorator also records
`dispytchr.action.duration`. `bootstrap.py` wraps the real objects.

Alternatives:
- Spans inside `SmtpEmailSender` and `EmailActionExecutor`: mixes SMTP or rendering with
  telemetry in the same class, and the application service could not import
  OpenTelemetry anyway.

### D3. A `Telemetry` object built by the composition root, no global provider

`adapters/outbound/telemetry/setup.py` builds a `Telemetry` (tracer, meter and logger
providers). With export on, they are SDK providers with OTLP exporters. With export off,
they are the no-op providers of the OpenTelemetry API. The providers are passed explicitly
to:
- `InstrumentedActionDispatcher`, `InstrumentedEmailSender` and `OtelCaptureObserver`;
- the SQLAlchemy `EngineTracer` of the engine (`Telemetry.instrument_engine`).
  `SQLAlchemyInstrumentor().instrument()` is not used: it is a process-wide singleton that
  also patches `create_engine`, so a second `bootstrap()` would get no SQL spans;
- `instrument_app(app, tracer_provider, meter_provider)` in the inbound HTTP adapter. It
  receives OpenTelemetry API types, not `Telemetry`, because an inbound adapter cannot
  import an outbound one. `bootstrap()` returns the providers on `Application`.

Tests build a `Telemetry` with in-memory exporters (`InMemorySpanExporter`,
`InMemoryMetricReader`, `InMemoryLogRecordExporter`).

The instrumentations report the old HTTP metric names (`http.server.duration` in ms)
unless `OTEL_SEMCONV_STABILITY_OPT_IN` holds `http`, and they read it once per process at
their first use. `instrument_app` and `Telemetry.instrument_engine` therefore add `http`
to it, unless it already holds `http` or `http/dup`, just before they instrument. Each does
it, as either may run first and the inbound adapter cannot import the outbound one. The
old attribute names that `http/dup` also reports (`http.user_agent`, `http.url`,
`http.target`) are on the deny-list, and the metrics `View` keeps `http.method` and
`http.status_code` too.

Alternatives:
- `set_tracer_provider()` and the other global setters, or the `opentelemetry-instrument`
  launcher: a global can be set only once per process, which breaks repeated `bootstrap()`
  calls and in-memory tests. The launcher also hides the setup from the code.

### D4. Opt-in: `settings.py` reads one flag, the SDK reads the rest

`Settings.telemetry_export` is `True` when `OTEL_EXPORTER_OTLP_ENDPOINT` is set and
`OTEL_SDK_DISABLED` is not `true`. A per-signal endpoint
(`OTEL_EXPORTER_OTLP_TRACES_ENDPOINT`...) set without it stops the start-up with an error,
so export never stays off silently. The OTLP exporters read every other `OTEL_*` variable
themselves (endpoint, headers such as SigNoz's `signoz-ingestion-key`, timeout,
compression), and the `Resource` reads `OTEL_SERVICE_NAME` and
`OTEL_RESOURCE_ATTRIBUTES`. This is the one documented exception to "configuration is read
by `settings.py` only": these variables are a standard shared by every OpenTelemetry tool,
and copying them into `DISPYTCHR_*` names would break the backends' setup guides.

Alternatives:
- `DISPYTCHR_OTEL_*` variables: non-standard; every backend's docs give `OTEL_*`.
- Always export: sends data to `localhost:4318` by default and logs connection errors on
  every instance that has no backend.

### D5. Redaction before export, plus an allow-list on HTTP metrics

- **Spans and logs**: `RedactingSpanExporter` and `RedactingLogExporter` wrap the OTLP
  exporters (and the in-memory ones in tests) and copy each span or log record without:
  - client address attributes (`client.address`, `client.port`,
    `network.peer.address`, `network.peer.port`, `net.peer.ip`, `net.sock.peer.addr`,
    `http.client_ip`);
  - `user_agent.original`, `url.query`, every `http.request.header.*` and
    `http.response.header.*`;
  - `exception.message`, and every line of `exception.stacktrace` that is not a frame
    (`  File ...` and the code under it). Removing only the last line is not enough: a
    chained exception repeats the message of its cause in the middle of the trace.
  - the status description of spans that dispytchr did not create: SQLAlchemy puts the
    database error message there. Our own spans keep their fixed summary.
- **Metrics**: an OpenTelemetry `View` keeps only `http.route`, `http.request.method` and
  `http.response.status_code` on the HTTP server metrics.
- **SQL**: the SQLAlchemy instrumentation records `db.statement` with placeholders, never
  the parameters. `enable_commenter` stays off.

The redaction uses a deny-list on top of what the instrumentation records today. A test
sends a request with a known IP, email and `X-Forwarded-For` and asserts that none appears
in the serialized spans, metrics and logs. A new default attribute in a library upgrade
therefore fails that test.

Alternatives:
- `server_request_hook`: runs after the attributes are set and cannot remove them.
- A `SpanProcessor`: `on_end` receives a read-only span.
- An allow-list of span attributes: safer, but it would also drop useful attributes that
  future instrumentations add (`db.*`, `rpc.*`). The deny-list plus the test is enough at
  this size.
- Redaction in an OpenTelemetry Collector: depends on each user's setup.

### D6. Logs: stdlib `logging`, logger `dispytchr`

- `bootstrap.py` configures the `dispytchr` logger (`Telemetry.configure_logging`, which
  replaces the handlers it added before), at `INFO`, with a `key=value` formatter on
  standard error. With export on, it also adds the `LoggingHandler` of
  `opentelemetry-instrumentation-logging` with the `Telemetry`'s logger provider. That handler links each record to the
  current trace and span.
- `bootstrap()` logs `application started` with the source ids, the SMTP server
  (`host:port`), its security mode and `telemetry_export`, so the logs show at once
  where emails go. It never logs an address, nor the SMTP username or password.
- `SmtpEmailSender` logs `email accepted` with the SMTP server once the server took the
  message: a missing email is then a delivery problem (spam, bounce), not a sending one.
- Records hold only `request_id`, `source_id`, `action_name`, `outcome` and
  `error_summary`, plus the two records above. `error_summary` is already a fixed text without any address
  (`SmtpEmailSender.error_summary`).
- Unhandled errors: a new pure-ASGI `UnhandledErrorMiddleware` in the HTTP adapter, inside
  CORS, catches the exception and logs `error` with `exception.type` and
  `exception.stacktrace` (the frames, from `traceback.format_tb`), without the message and
  without `exc_info`, so no handler can format the message either. It answers the same plain
  `500 Internal Server Error` as Starlette does today, and does not re-raise, so uvicorn
  never logs the message. The request span ends with status `500`, so it is marked as an
  error.

Alternatives:
- `structlog` or JSON logs: another dependency for a handful of records.
- An exception handler registered for `Exception`: Starlette re-raises after it.

### D7. OTLP over HTTP/protobuf

SigNoz, Grafana Alloy, Jaeger and the Collector accept OTLP/HTTP on port 4318. HTTP avoids
`grpcio` and its native wheels, which come late for each new Python version (dispytchr
targets 3.14). `OTEL_EXPORTER_OTLP_PROTOCOL` is therefore not supported; the README says
so.

### D8. Server without access log

`make dev` and `make run` call `uvicorn` directly, with `--no-access-log`
(`--reload` for `dev`). `fastapi dev/run` has no flag for it. The request span and
`http.server.request.duration` replace the access log.

### D9. Telemetry names

| Name | Kind | Attributes |
|------|------|------------|
| `dispytchr.requests.captured` | counter | `dispytchr.source.id` |
| `dispytchr.action.attempts` | counter | `dispytchr.source.id`, `dispytchr.action.name`, `dispytchr.action.outcome` |
| `dispytchr.action.duration` | histogram (s) | `dispytchr.action.name`, `dispytchr.action.outcome` (`succeeded` or `failed`) |
| `action <name>` | span | `dispytchr.action.name`, `dispytchr.action.template` |
| `email send` | span | none (error status with the summary) |

The attributes are bounded: sources and actions are declared in configuration. A request
id never goes into a metric attribute; it goes into logs only.

### D10. ADR

D3, D4 and D5 are recorded as `docs/adr/0004-opentelemetry-observability.md`.

## Risks / Trade-offs

- [The FastAPI and SQLAlchemy instrumentations are beta (`0.x`) and may rename
  attributes] → pinned to a minor version; the personal data test fails if a new
  attribute leaks data.
- [The OpenTelemetry logs SDK is still marked experimental (`opentelemetry.sdk._logs`)]
  → used only in `setup.py`; a rename touches one file.
- [The deny-list misses an attribute that a library adds later] → the end-to-end test with
  a known IP and email (D5).
- [The batch processors flush in a background thread; telemetry from the last seconds is
  lost on a hard kill] → acceptable; on a normal shutdown the SDK flushes at exit.
- [An unreachable backend fills standard error with export errors] → the exporters log
  their failures through their own loggers, and dispytchr's answers do not change (spec
  "Backend unreachable").

## Migration Plan

1. Deploy as usual: export stays off until `OTEL_EXPORTER_OTLP_ENDPOINT` is set.
2. Set `OTEL_EXPORTER_OTLP_ENDPOINT` (and `OTEL_EXPORTER_OTLP_HEADERS` for SigNoz Cloud),
   then restart.
3. Rollback: unset the variable and restart.
4. Whoever runs dispytchr with their own command instead of `make run` must add
   `--no-access-log` (CHANGELOG).
