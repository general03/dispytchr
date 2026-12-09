# Architecture

dispytchr follows a **hexagonal architecture** (Alistair Cockburn's *ports & adapters*).
The business core knows nothing about frameworks, databases or user interfaces; those
plug in from the outside through explicit contracts.

## Layers

```
        ┌──────────────────────── adapters ────────────────────────┐
        │  inbound (HTTP, worker)           outbound (DB, APIs...) │
        │        │                                   ▲             │
        │        ▼                                   │             │
        │  ┌──────────────────── application ───────────────────┐  │
        │  │ ports.inbound ◄── use_cases ──► ports.outbound     │  │
        │  │                      │      services ──┘           │  │
        │  │                      │                             │  │
        │  │              ┌─────── domain ───────┐              │  │
        │  │              │ model · services ·   │              │  │
        │  │              │ errors               │              │  │
        │  │              └──────────────────────┘              │  │
        │  └────────────────────────────────────────────────────┘  │
        └──────────────────────────────────────────────────────────┘
   bootstrap.py wires everything · asgi.py serves it · worker.py runs actions
```

| Layer | Responsibility | May import |
|-------|----------------|------------|
| `domain` | Entities, value objects, business rules, domain errors | stdlib, `domain` |
| `application` | Use cases; inbound ports (offered) and outbound ports (needed); application services (`services/`, see [Application services](#application-services)) | stdlib, `domain`, `application` |
| `adapters.inbound` | Translate an external stimulus (HTTP request, worker loop) into a call to an inbound port | everything except the composition root and `adapters.outbound` |
| `adapters.outbound` | Implement an outbound port with a concrete technology | everything except the composition root and `adapters.inbound` |
| `bootstrap`, `asgi`, `worker`, `export_newsletter` | Composition root: build use cases with their adapters, then the FastAPI app, the worker or the export command | everything |
| `settings` | Settings read from `DISPYTCHR_*` environment variables, plus whether telemetry export is on (see [Observability](#observability)); imported only by `bootstrap` | stdlib |
| `sources` | Declared request sources (configuration as code); imported only by `bootstrap` | stdlib, `domain` |

## Dependency rule

Inside the hexagon, dependencies always point inwards:

```
adapters.inbound ──► application ──► domain ◄── application ◄── adapters.outbound
      (HTTP)        (ports.inbound)            (ports.outbound)      (Postgres, clock...)
```

- The **domain** imports only itself and the standard library.
- The **application** imports the domain and its own ports. A use case knows its outbound
  ports as `Protocol`s (`SourceCatalog`, `UnitOfWorkFactory`...), never their
  implementations.
- An **inbound adapter** calls inbound ports; an **outbound adapter** implements outbound
  ports. Neither imports the other.
- **One allowed exception**: an inbound adapter may *read* outbound ports for its own
  technical concerns, never for business rules. The HTTP adapter uses `SourceCatalog` to
  check the `Origin`, apply the rate limit and configure CORS, and `IdGenerator` to answer
  the honeypot with a believable id. It receives these ports from `create_app`, as
  `Protocol`s; it never builds an `InMemorySourceCatalog` itself. Anything that changes
  stored data or applies a business rule goes through an inbound port (a use case).

### Inbound or outbound: who calls whom?

An adapter is inbound or outbound depending on **who starts the call**, not on whether
it uses the network.

| | Inbound (*driving*) | Outbound (*driven*) |
|---|---|---|
| Who starts the call | the outside world | the application |
| Role | **trigger** a use case | **provide** something a use case needs |
| Link to the port | **calls** an inbound port | **implements** an outbound port |
| In dispytchr | the HTTP router | PostgreSQL, `InMemorySourceCatalog`, `SmtpEmailSender`, `SlackWebhookNotifier`, `SystemClock`, `UuidV7Generator`, `OtelCaptureObserver` |

`UuidV7Generator` is outbound because the use case asks for an id
(`self._ids.new_id()`): the application has a need, declares it as the `IdGenerator`
port, and the adapter fulfils it with `uuid.uuid7()`. Storing a contact works the same
way with `UnitOfWork` and PostgreSQL.

"Outbound" means outside the business core, not outside the machine. The system clock
and the random generator never leave the process, but the domain must not call them
directly either: they are dependencies like a database, and tests replace them with
`FixedClock` and `SequentialIds`.

### The composition root may import everything

Something has to choose which implementation is plugged into each port. That is the job
of the **composition root**, which sits outside the hexagon:

- `bootstrap.py` instantiates the concrete adapters (`InMemorySourceCatalog`,
  `SqlUnitOfWorkFactory`, `SmtpEmailSender`, `SlackWebhookNotifier` when
  `DISPYTCHR_SLACK_WEBHOOK_URL` is set, `SystemClock`, `UuidV7Generator`), loads the
  email templates and the sources, builds the `EmailActionExecutor`, the
  `NotificationActionExecutor` and the `ActionRouter` over them, and injects them into
  the use cases. It also builds the `Telemetry`, wraps the action dispatcher and the email
  sender in their instrumented decorators, and returns the tracer and meter providers.
  `asgi.py` builds the FastAPI app from it and instruments it; `worker.py` hands the
  `RunPendingActions` use case to the worker loop; `export_newsletter.py` hands the use
  cases to the export command line. All four may import any module.
- `settings.py` is configuration read by `bootstrap.py` only. The sources come from the
  module named by `DISPYTCHR_SOURCES_MODULE`, loaded by the outbound adapter
  `in_memory/sources_module.load_sources` (like `email/templates.load_templates` for the
  templates); `sources.py` is the example used by `make dev`. Your own sources module lives
  outside the repository.

The rule is one-way: the composition root knows every layer, and **no layer imports the
composition root**. Concrete choices therefore live in a single place: swapping the
in-memory source catalog for a database one changes one line of `bootstrap.py`, and
neither the use case nor the router.

Red flags: a use case or a router importing a concrete adapter, an adapter importing
`bootstrap`, `asgi`, `worker`, `export_newsletter`, `settings` or `sources`, or an inbound adapter importing an outbound
one. `tests/architecture/test_dependency_rule.py` fails on each of them.

## Conventions

- **Ports are `typing.Protocol`s.** Adapters satisfy them structurally and never inherit
  from the core; mypy (strict) checks conformance at the injection point in `bootstrap.py`.
- **Ports are named after the need**, not the technology: `TaskRepository`, `Clock`,
  `Notifier` — not `SqlAlchemyRepo`.
- **Constructor injection** only: a use case receives its outbound ports in `__init__`.
  No service locator, no global state.
- **No I/O in the domain.** Time, randomness and identifiers are outbound ports too, which
  keeps the domain deterministic and trivially testable.
- **Errors**: the domain raises subclasses of `DomainError`; adapters map them to their
  own representation. In the HTTP adapter, `errors.py` turns them into status codes
  (`DomainError` → 422 by default).
- **Third-party dependencies** (FastAPI, Pydantic, drivers...) live only in adapters.

## Domain model

| Concept | Kind | Notes |
|---------|------|-------|
| `Email` | value object | Trimmed and lowercased by `Email.parse`; one `@`, non-empty local part, dotted domain, no whitespace, at most 254 characters. Raises `InvalidEmail`. |
| `ContactId`, `RequestId`, `ConsentId` | value objects | Wrap a UUID (v7, from the `IdGenerator` port). |
| `SourceId` | value object | Lowercase letters, digits and hyphens. |
| `Timestamp` | value object | Wraps a timezone-aware `datetime` (raises `InvalidTimestamp` otherwise); ordered, compared by instant. Every moment of the model (`first_seen_at`, `granted_at`, `received_at`) and `Clock.now()` use it. |
| `Contact` | aggregate | One per normalized email. Owns its consents: at most one active `Consent` per purpose, each holding the `ConsentProof`s (timestamp, source, request, wording version) that granted or renewed it. Unticking the box never withdraws a consent. `consented_through(purpose, request_id)` says whether a given request granted or renewed it. |
| `CustomerRequest` | aggregate | One per submission, immutable: source, reception time, contact, submitted payload (honeypot excluded). |
| `Source`, `RateLimit` | value objects | Kind (`public`: allowed origins; `server`: SHA-256 of its key, checked by `accepts_key`), consent wording version, rate limit, actions. Validated on construction (`InvalidSource`). |
| `EmailAction`, `NotificationAction` (`Action` is either) | value objects | `EmailAction`: name, template, parameters (e.g. `link_url`) and cooldown. `NotificationAction`: name only, no cooldown (`cooldown` is `None`). Raise `InvalidAction`. |
| `DeclaredSources` | value object | All the served sources, checked as a whole: unique identifiers, and action names unique across sources (the cooldown looks attempts up by action name). Used by every `SourceCatalog`, fakes included. |
| `DispatchPolicy` | value object | `Source.dispatch_policy`: the source's actions, in the order they run; names are unique within a source. |
| `ActionAttempt`, `AttemptOutcome` | value objects | The final outcome of an action for a request: `succeeded`, `failed` (with an error summary, after the last try) or `skipped`. Holds no address and no message body. `is_within_cooldown(cooldown, now)` is the cooldown rule: only a success starts a cooldown. |
| `PendingAction`, `RetryPolicy` | entity, value object | An action queued for a request and not finished yet: position in the source's actions, tries so far, next due time, last error. `record_failure(error, now)` returns the action rescheduled after the policy's delay, or `None` after the last try. `RETRY_POLICY`: 5 tries, 1 minute doubling, capped at 1 hour. |

## Ports

| Port | Direction | Implemented by |
|------|-----------|----------------|
| `CaptureRequestPort` (`IncomingCustomerRequest` → `CaptureResult`) | inbound | `CaptureRequest` use case |
| `RunPendingActionsPort` (`run_next() -> bool`) | inbound | `RunPendingActions` use case |
| `ExportNewsletterContactsPort` (`ExportPeriod`, optional `send_to: Email` → `ExportFile`) | inbound | `ExportNewsletterContacts` use case |
| `SourceCatalog` | outbound | `adapters/outbound/in_memory.InMemorySourceCatalog` (built from the `SOURCES` of `DISPYTCHR_SOURCES_MODULE`, loaded by `load_sources`, plus `DISPYTCHR_EXTRA_ALLOWED_ORIGINS`) |
| `UnitOfWork` (`contacts: ContactRepository`, `requests: CustomerRequestRepository`, `attempts: ActionAttemptRepository`, `pending_actions: PendingActionRepository`, `commit()`) and `UnitOfWorkFactory` | outbound | `adapters/outbound/postgres.SqlUnitOfWork` / `SqlUnitOfWorkFactory` |
| `ActionDispatcher` (`run(action, request, contact)`, raises `ActionFailed`) | outbound | `application/services.ActionRouter` |
| `TeamNotifier` (`notify(text)`, raises `NotificationNotSent`) | outbound | `adapters/outbound/slack.SlackWebhookNotifier` |
| `EmailSender` (`OutgoingEmail` with optional `attachments`, raises `EmailNotSent`) | outbound | `adapters/outbound/email.SmtpEmailSender` |
| `Clock` | outbound | `adapters/outbound/system.SystemClock` |
| `IdGenerator` | outbound | `adapters/outbound/system.UuidV7Generator` |
| `CaptureObserver` (`request_captured`, `action_attempted`, `action_try_failed`) | outbound | `adapters/outbound/telemetry.OtelCaptureObserver` |

A unit of work is one transaction: nothing is persisted unless `commit()` is called
inside its `with` block. Use cases run in FastAPI's threadpool, so they receive a
factory and build one unit of work per execution.

## Application services

`application/services/` holds the logic that a use case needs but that is neither a
business rule (domain) nor a technology (adapter). Today it is how an action becomes an
email or a team notification:

| Service | Role |
|---------|------|
| `ActionRouter` | Implements the `ActionDispatcher` port: hands each action to the executor of its type (`match`, checked exhaustive by mypy). |
| `NotificationActionExecutor` | Runs a `NotificationAction` on top of the `TeamNotifier` port: `New request on <source id> (newsletter: yes\|no)`, never the contact's address. Built without a notifier (no webhook configured), it stops the start-up if a source declares a notification action. |
| `EmailActionExecutor` | Runs an `EmailAction` on top of the `EmailSender` port: finds the action's template, fills it with the action's parameters, addresses it to the contact and hands the `OutgoingEmail` to the sender. It checks every declared action when built (known template, every placeholder given), so a broken declaration stops the start-up instead of failing on a visitor's request. |
| `EmailTemplate` | Subject and bodies of an email with `$name` placeholders. Escapes the values in the HTML body only. |
| `NewsletterExportFile` | Builds the CSV of the newsletter export (header `email,source`, one line per contact with its address and `Consent.granted_from`, the source of its first proof; stdlib `csv`) and its dated filename. Leaves out the addresses a spreadsheet would read as a formula (starting with `=`, `+` or `-`). |

Why not elsewhere:

- **Not a use case**: nobody calls it from outside. `RunPendingActions` only knows the
  `ActionDispatcher` port and does not care how an action runs.
- **Not an adapter**: choosing the template and filling it uses no technology (stdlib
  `string.Template` only) and stays the same whatever sends the email. The SMTP adapter
  only delivers an `OutgoingEmail` that is already built; reading the template files is
  the job of `adapters/outbound/email/templates.py`.
- **Not the domain**: rendering a message is not a business rule. The domain only knows
  that a source declares an `EmailAction` with a template name and parameters.

An application service follows the same rules as a use case: stdlib, `domain` and
`application` only, its ports injected by `bootstrap.py`, unit tests with fakes.

## Capture flow

```
Browser ──POST /sources/{id}/requests──► BodySizeLimitMiddleware (413)
  │                                       CORSMiddleware (preflight, headers)
  ▼
routers/requests.py  ProtectedSourceDep (dependencies.py): SourceCatalog.get (404), Origin check (403),
  │                  rate limit per (source, client IP) (429); honeypot → 201, no call
  ▼
CaptureRequest.execute(IncomingCustomerRequest)
  ├─ SourceCatalog.get(source_id)           UnknownSource → 404
  ├─ Email.parse(raw)                       InvalidEmail → 422
  └─ with unit_of_work() as uow:
       contact = uow.contacts.get_by_email(email) or Contact.new(...)
       contact.record_newsletter_consent(proof)      only if consent was given
       request = CustomerRequest.receive(...)
       uow.contacts.save(contact); uow.requests.add(request)
       for each action: uow.pending_actions.add(PendingAction.queue(...))   due now
       uow.commit()                                  request and its actions, or nothing
  returns CaptureResult(request_id)

router: 201 SubmissionResponse
```

## Worker flow

Actions run in a separate process, `dispytchr-worker` (see
[ADR 0005](adr/0005-asynchronous-action-dispatch.md)): the visitor never waits for an SMTP
server, and a failed try is retried later instead of being lost.

```
worker.py ──► adapters/inbound/worker  Worker.run_forever (poll every 2 s when idle)
                                       or Worker.run_once (--once: drain, then exit)
                                       SIGTERM / SIGINT: stop after the current action
  ▼
RunPendingActions.run_next()
  ├─ with unit_of_work(): claim_due(now, LEASE); commit   one action, leased for 5 minutes
  ├─ load its request and contact; find the action in the source's declaration
  │     no longer declared → ActionAttempt.failed("action no longer declared")
  ├─ last success within the cooldown → ActionAttempt.skipped   (actions with a cooldown only)
  └─ ActionDispatcher.run(action, request, contact)       outside any transaction
        ActionFailed → pending.record_failure(...)
             retry left → reschedule (lease freed), observer.action_try_failed
             last try   → ActionAttempt.failed(summary)
  finished: with unit_of_work(): attempts.add(attempt); pending_actions.remove; commit
            observer.action_attempted
```

Delivery is at least once: a worker that dies between the send and the commit leaves the
row leased, and the action runs again once the lease ends. Several workers may run at the
same time: `FOR UPDATE SKIP LOCKED` gives each due action to one of them only. The cooldown
is checked on every try, so a retry does not send an email that another request already
delivered. Without a worker, requests are stored but no action runs.

An unexpected error in the worker (database down, a bug) is logged like in the HTTP
adapter, with its type and frames but never its message (`adapters/inbound/error_log.py`),
and the worker carries on after its poll interval.

`NotificationActionExecutor` posts one line through `TeamNotifier`; `SlackWebhookNotifier`
sends it to a Slack incoming webhook (stdlib `urllib`, 10-second timeout) and turns a
refusal, a timeout or a connection error into `NotificationNotSent` (`notification
refused: http 404`, `notification timeout`, `notification unreachable`), never with the
webhook URL, which is a secret.

`EmailActionExecutor` renders the action's template (`string.Template`, values
HTML-escaped in the HTML part) and calls `EmailSender`; it turns `EmailNotSent` into
`ActionFailed`. When built, it checks every action of every source: an unknown template,
or a placeholder without a parameter, raises `InvalidSource` naming the source and the
action, so the application does not start. Templates are loaded from the directory named
by `DISPYTCHR_TEMPLATES_DIR` with `load_templates()` (the example lives in
`adapters/outbound/email/templates/`).

Once the request is committed, `CaptureRequest` calls `CaptureObserver.request_captured`;
once each attempt is committed, the worker calls `CaptureObserver.action_attempted`, and
`action_try_failed` after each failed try that will be retried (see
[Observability](#observability)). Nothing is reported when storage fails.

HTTP protections (origin or key, CORS, rate limit, honeypot, body size) are concerns of
the inbound adapter, not business rules. `get_protected_source` checks the caller by the
source's kind: the `Origin` of a `public` source (403), the `Authorization: Bearer` key
of a `server` source (401). Only `public` sources give origins to CORS. The rate limiter is in memory, so the API runs as a
single worker. Client IPs never leave the HTTP adapter.

## Newsletter export flow

`dispytchr-export-newsletter` lists the contacts with an active newsletter consent as a
CSV file, for a newsletter platform that only imports lists. It is a short command, so a
scheduled job can run it where nobody can open a shell.

```
export_newsletter.py ──► adapters/inbound/newsletter_export  argparse: --since | --last-days,
  │                                                          --send-to (Email.parse); a wrong
  │                                                          option exits 2 before bootstrap()
  ▼
ExportNewsletterContacts.execute(period, send_to)
  ├─ with unit_of_work(): contacts.with_active_consent(NEWSLETTER, period.start(now))
  │     one query: contacts joined with their consents, a proof granted on or after
  │     the start, ordered by first proof; no commit
  ├─ NewsletterExportFile.build(contacts, today) → ExportFile(filename, content, count)
  └─ with send_to: EmailSender.send(OutgoingEmail(..., attachments=(Attachment(...),)))
        EmailNotSent → exit 1 with its summary
without --send-to: the command line writes ExportFile.content to standard output
log "newsletter exported" (count, sent)                never an address
```

The use case sends the email, not the command line (an inbound adapter does not write through an
outbound port). An unexpected error is logged like in the worker, without its message,
and the command exits with status 1. The file is fully built before the first byte is
written or sent, so a failure never leaves half a file.

## Persistence (PostgreSQL)

`adapters/outbound/postgres` maps domain objects to tables explicitly with SQLAlchemy
Core (no ORM, see [ADR 0003](adr/0003-postgresql-sqlalchemy-core.md)):

- `contacts(id, email UNIQUE, first_seen_at)`
- `customer_requests(id, contact_id, source_id, received_at, payload JSONB)`
- `consents(id, contact_id, purpose, granted_at, source_id, request_id, wording_version)`:
  one row per proof; `request_id` references `customer_requests` with a deferred
  constraint, checked at commit.
- `action_attempts(request_id, action_name, attempted_at, outcome, error_summary)`:
  primary key `(request_id, action_name)`. No address: `last_success` reaches the
  contact by joining `customer_requests`.
- `pending_actions(request_id, action_name, position, tries, due_at, locked_until,
  last_error)`: the outbox of actions still to run, primary key `(request_id,
  action_name)`, indexed on `due_at`. A row is removed in the transaction that stores its
  attempt.

Inside the adapter, each module has one job:

| Module | Job |
|--------|-----|
| `engine.py` | `make_engine`: connection pool configuration |
| `tables.py` | table definitions (the database schema, used by Alembic) |
| `mappers.py` | conversions between table rows and domain objects, both ways; pure, unit-tested |
| `repositories.py` | SQL queries; rows go through `mappers.py` |
| `unit_of_work.py` | one transaction per use case execution |

Migrations live in `adapters/outbound/postgres/migrations` (Alembic, `make migrate`).
An integration test checks that they match the table definitions.

## HTTP adapter (FastAPI)

```
adapters/inbound/http/
├── app.py            # create_app(use_cases, sources=, ids=, settings=) -> FastAPI
├── dependencies.py   # HttpContext (stored in app.state), ContextDep, UseCasesDep, SourcesDep, IdsDep, SettingsDep, RateLimiterDep, ProtectedSourceDep
├── errors.py         # DomainError -> HTTP response (UnknownSource 404, others 422)
├── protection.py     # body size limit, client IP behind proxies, rate limiter
├── settings.py       # HttpSettings (trusted proxies, body limit, API docs on or off)
├── telemetry.py      # instrument_app: request spans and HTTP metrics, /health excluded
├── unhandled_error.py # UnhandledErrorMiddleware: plain 500, error logged without its message
├── routers/          # one APIRouter per resource
└── schemas/          # Pydantic DTOs, one per module named after the class:
                      # submission_request.py -> SubmissionRequest (input), *_response.py -> XResponse (output)
```

- `create_app` **receives** the use cases (`application.use_cases.UseCases`) and the
  outbound ports it needs for HTTP concerns (source catalog for CORS and origin checks,
  id generator for the honeypot) instead of building them: the adapter never imports
  `bootstrap`, and tests inject fakes.
- Every route declares a response model for each status it can answer, so the OpenAPI
  document is the full contract. Errors are always `ErrorResponse` (`{"detail": str}`),
  request validation errors included.
- The OpenAPI document and its pages (`/openapi.json`, `/docs`, `/redoc`) are served only
  when `DISPYTCHR_API_DOCS=true` (`HttpSettings.api_docs`); tests read `app.openapi()`.
- Routers stay thin: validate input with a Pydantic schema, map it to domain objects,
  call the use case through `UseCasesDep`, map the result back to a response schema.
- Pydantic models are DTOs of the HTTP contract, not domain models: the domain keeps its
  own dataclasses so the API shape can evolve without touching business rules.
- Use FastAPI's `Depends` only for HTTP concerns (auth, pagination, the use cases
  themselves). Wiring of outbound adapters stays in `bootstrap.py`.

## Observability

dispytchr reports traces, metrics and logs with OpenTelemetry, and exports them over
OTLP/HTTP only when `OTEL_EXPORTER_OTLP_ENDPOINT` is set (see
[ADR 0004](adr/0004-opentelemetry-observability.md)).

Besides the records of the flow below, `bootstrap()` logs `application started` with the
SMTP server and its security mode (never an address or the login), and `SmtpEmailSender`
logs `email accepted` once the SMTP server took a message. A missing email after that
record is a delivery problem (spam filter, bounce), not a sending one.

```
asgi.py
  application = bootstrap()                      builds Telemetry from settings.telemetry_export
  app = create_app(...)
  instrument_app(app, tracer_provider, meter_provider)   inbound HTTP adapter

POST /sources/{source_id}/requests
  OpenTelemetry ASGI middleware (outermost)      request span, http.server.request.duration
   └ CORS ─ UnhandledErrorMiddleware ─ body size ─ router
       └ CaptureRequest.execute
           ├ SQL statements                      spans from the engine's EngineTracer
           └ observer.request_captured(...)      CaptureObserver: counter + log record

dispytchr-worker
  RunPendingActions.run_next
   ├ SQL statements                              spans from the engine's EngineTracer
   ├ skipped → observer.action_attempted(source, attempt)
   └ run     → InstrumentedActionDispatcher.run   "action <name>" span + duration
                 └ ActionRouter.run
                     ├ EmailActionExecutor.run
                     │   └ InstrumentedEmailSender.send  "email send" span
                     │       └ SmtpEmailSender.send
                     └ NotificationActionExecutor.run
                         └ SlackWebhookNotifier.notify   (no span of its own)
               failed, retry left → observer.action_try_failed(source, pending)  warning log
               finished           → observer.action_attempted(source, attempt)

export: batch processors → RedactingSpanExporter / RedactingLogExporter → OTLP exporters
```

`adapters/outbound/telemetry/`:

| Module | Job |
|--------|-----|
| `setup.py` | `Telemetry`: tracer, meter and logger providers (SDK with OTLP exporters, or the API no-op ones), the HTTP metrics `View`, the engine instrumentation and the logging of the `dispytchr` logger (`key=value` on standard error, plus the backend when exporting) |
| `redaction.py` | `RedactingSpanExporter`, `RedactingLogExporter`: drop client addresses, headers, user agent, query string and exception messages before export |
| `capture_observer.py` | `OtelCaptureObserver`: `dispytchr.requests.captured` and `dispytchr.action.attempts` counters, one log record per capture, per attempt and per failed try |
| `instrumented_action_dispatcher.py`, `instrumented_email_sender.py` | decorators of the `ActionDispatcher` and `EmailSender` ports: one span per run or send, marked as an error with the summary of `ActionFailed` / `EmailNotSent` |
| `names.py` | metric, span and attribute names |
| `key_value_formatter.py` | the standard error format, which never writes an exception message |

Why a port and decorators: a `skipped` attempt never reaches the dispatcher, so only the
use case can report it, through the `CaptureObserver` port (no OpenTelemetry in the
application layer). Spans around an action or an email come from decorators, so
`SmtpEmailSender` and `EmailActionExecutor` stay free of telemetry.

No global OpenTelemetry state: the providers are passed explicitly, so `bootstrap()` can
run many times and tests inject in-memory exporters (`tests/unit/in_memory_telemetry.py`).

Configuration is the one exception to "read by `settings.py` only": `settings.py` reads
whether export is on (`OTEL_EXPORTER_OTLP_ENDPOINT` set, `OTEL_SDK_DISABLED` not `true`),
and the OpenTelemetry SDK reads the other standard `OTEL_*` variables itself.

Personal data never reaches telemetry: records carry ids only (request, source, action),
the redacting exporters and the HTTP metrics `View` remove what the libraries record by
default, the unhandled error log keeps the exception type and frames without the message,
and the server runs without access log (`--no-access-log`).

## Testing strategy

| Suite | Target | Doubles |
|-------|--------|---------|
| `tests/unit` | domain, use cases, worker loop | in-memory fakes implementing outbound ports (`tests/unit/fakes.py`) |
| `tests/integration` | adapters | `fastapi.testclient.TestClient` over `create_app(fakes)`; PostgreSQL and Mailpit in containers (testcontainers, needs Docker) for the storage and SMTP adapters |
| `tests/architecture` | dependency rule | static analysis of imports with `ast` |

## Adding a feature — typical flow

1. Model the concept in `domain/model/` (with its invariants and unit tests).
2. Declare the inbound port in `application/ports/inbound/` and the outbound ports it needs
   in `application/ports/outbound/`.
3. Implement the use case in `application/use_cases/`, tested with fakes.
4. Expose the use case on `UseCases` (`application/use_cases/__init__.py`), typed with its port.
5. Implement the outbound adapters in `adapters/outbound/`, with integration tests.
6. Add the router and its schemas in `adapters/inbound/http/`, include it in `create_app`.
7. Wire everything in `bootstrap.py`.

To add a request source sharing the browser payload, declare it in your sources module
(`DISPYTCHR_SOURCES_MODULE`, see `src/dispytchr/sources.py` for an example). To send
another email after a capture, add an `EmailAction` to the source's `actions` and its
template files in your templates directory (`DISPYTCHR_TEMPLATES_DIR`). A source with a provider-specific payload (webhook) gets its
own inbound adapter.

Decisions are recorded as ADRs in [`docs/adr/`](adr/).
