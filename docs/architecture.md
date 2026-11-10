# Architecture

dispytchr follows a **hexagonal architecture** (Alistair Cockburn's *ports & adapters*).
The business core knows nothing about frameworks, databases or user interfaces; those
plug in from the outside through explicit contracts.

## Layers

```
        ┌──────────────────────── adapters ────────────────────────┐
        │  inbound (HTTP/FastAPI)           outbound (DB, APIs...) │
        │        │                                   ▲             │
        │        ▼                                   │             │
        │  ┌──────────────────── application ───────────────────┐  │
        │  │ ports.inbound ◄── use_cases ──► ports.outbound     │  │
        │  │                      │                             │  │
        │  │              ┌─────── domain ───────┐              │  │
        │  │              │ model · services ·   │              │  │
        │  │              │ errors               │              │  │
        │  │              └──────────────────────┘              │  │
        │  └────────────────────────────────────────────────────┘  │
        └──────────────────────────────────────────────────────────┘
              bootstrap.py wires everything · asgi.py serves it
```

| Layer | Responsibility | May import |
|-------|----------------|------------|
| `domain` | Entities, value objects, business rules, domain errors | stdlib, `domain` |
| `application` | Use cases; inbound ports (offered) and outbound ports (needed) | stdlib, `domain`, `application` |
| `adapters.inbound` | Translate an external stimulus (HTTP request) into a call to an inbound port | everything except the composition root and `adapters.outbound` |
| `adapters.outbound` | Implement an outbound port with a concrete technology | everything except the composition root and `adapters.inbound` |
| `bootstrap`, `asgi` | Composition root: build use cases with their adapters, then the FastAPI app | everything |
| `settings` | Settings read from `DISPYTCHR_*` environment variables; imported only by `bootstrap` | stdlib |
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
| In dispytchr | the HTTP router | PostgreSQL, `InMemorySourceCatalog`, `SystemClock`, `UuidV7Generator` |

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
  `SqlUnitOfWorkFactory`, `SystemClock`, `UuidV7Generator`) and injects them into the use
  cases. `asgi.py` builds the FastAPI app from it. Both may import any module.
- `settings.py` and `sources.py` are configuration read by `bootstrap.py` only.

The rule is one-way: the composition root knows every layer, and **no layer imports the
composition root**. Concrete choices therefore live in a single place: swapping the
in-memory source catalog for a database one changes one line of `bootstrap.py`, and
neither the use case nor the router.

Red flags: a use case or a router importing a concrete adapter, an adapter importing
`bootstrap`, `asgi`, `settings` or `sources`, or an inbound adapter importing an outbound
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
| `Contact` | aggregate | One per normalized email. Owns its consents: at most one active `Consent` per purpose, each holding the `ConsentProof`s (timestamp, source, request, wording version) that granted or renewed it. Unticking the box never withdraws a consent. |
| `CustomerRequest` | aggregate | One per submission, immutable: source, reception time, contact, submitted payload (honeypot excluded). |
| `Source`, `RateLimit` | value objects | Kind (`public`), allowed origins, consent wording version, rate limit. Validated on construction (`InvalidSource`). |

## Ports

| Port | Direction | Implemented by |
|------|-----------|----------------|
| `CaptureRequestPort` (`IncomingCustomerRequest` → `CaptureResult`) | inbound | `CaptureRequest` use case |
| `SourceCatalog` | outbound | `adapters/outbound/in_memory.InMemorySourceCatalog` (built from `sources.SOURCES` plus `DISPYTCHR_EXTRA_ALLOWED_ORIGINS`) |
| `UnitOfWork` (`contacts: ContactRepository`, `requests: CustomerRequestRepository`, `commit()`) and `UnitOfWorkFactory` | outbound | `adapters/outbound/postgres.SqlUnitOfWork` / `SqlUnitOfWorkFactory` |
| `Clock` | outbound | `adapters/outbound/system.SystemClock` |
| `IdGenerator` | outbound | `adapters/outbound/system.UuidV7Generator` |

A unit of work is one transaction: nothing is persisted unless `commit()` is called
inside its `with` block. Use cases run in FastAPI's threadpool, so they receive a
factory and build one unit of work per execution.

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
       uow.contacts.save(contact); uow.requests.add(request); uow.commit()
```

HTTP protections (origin, CORS, rate limit, honeypot, body size) are concerns of the
inbound adapter, not business rules. The rate limiter is in memory, so the API runs as a
single worker. Client IPs never leave the HTTP adapter.

## Persistence (PostgreSQL)

`adapters/outbound/postgres` maps domain objects to tables explicitly with SQLAlchemy
Core (no ORM, see [ADR 0003](adr/0003-postgresql-sqlalchemy-core.md)):

- `contacts(id, email UNIQUE, first_seen_at)`
- `customer_requests(id, contact_id, source_id, received_at, payload JSONB)`
- `consents(id, contact_id, purpose, granted_at, source_id, request_id, wording_version)`:
  one row per proof; `request_id` references `customer_requests` with a deferred
  constraint, checked at commit.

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
├── settings.py       # HttpSettings (trusted proxies, body limit)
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
- Routers stay thin: validate input with a Pydantic schema, map it to domain objects,
  call the use case through `UseCasesDep`, map the result back to a response schema.
- Pydantic models are DTOs of the HTTP contract, not domain models: the domain keeps its
  own dataclasses so the API shape can evolve without touching business rules.
- Use FastAPI's `Depends` only for HTTP concerns (auth, pagination, the use cases
  themselves). Wiring of outbound adapters stays in `bootstrap.py`.

## Testing strategy

| Suite | Target | Doubles |
|-------|--------|---------|
| `tests/unit` | domain, use cases | in-memory fakes implementing outbound ports (`tests/unit/fakes.py`) |
| `tests/integration` | adapters | `fastapi.testclient.TestClient` over `create_app(fakes)`; PostgreSQL in a container (testcontainers, needs Docker) for the storage adapter |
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

To add a request source sharing the browser payload, declare it in
`src/dispytchr/sources.py`. A source with a provider-specific payload (webhook) gets its
own inbound adapter.

Decisions are recorded as ADRs in [`docs/adr/`](adr/).
