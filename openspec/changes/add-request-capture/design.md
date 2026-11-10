## Context

dispytchr is a FastAPI skeleton on a hexagonal architecture (see
`docs/architecture.md`): `create_app(use_cases)` factory, `UseCases` dataclass, a
`DomainError` mapped to `422 {"detail": ...}`, and no persistence yet. The first source
is a static landing page that will call the API from the browser, so the entry point is
public and cannot hold a secret.

## Goals / Non-Goals

**Goals**

- Capture a submission from the landing page, store the contact, the request and the
  consent in PostgreSQL, answer `201`.
- Keep the domain free of FastAPI, Pydantic and SQL.
- Make the next change (`add-action-dispatch`) a pure addition: a new port called by the
  same use case after the capture is committed.

**Non-Goals**

- Actions, webhook sources, idempotency keys, import, retention, erasure.

## Flow

```
Browser ──POST /sources/solid-ebook/requests──► routers/requests.py
  │  (CORS, Origin check, rate limit, honeypot, body size: HTTP concerns)
  ▼
CaptureRequest.execute(IncomingCustomerRequest)            application/use_cases
  ├─ SourceCatalog.get(source_id)                 outbound port (in-memory adapter)
  ├─ Email.parse(raw)                             domain value object
  ├─ with uow:                                    UnitOfWork port
  │    contact = uow.contacts.get_by_email(email) or Contact.new(...)
  │    contact.record_newsletter_consent(...) if consent
  │    request = CustomerRequest.receive(...)
  │    uow.contacts.save(contact); uow.requests.add(request); uow.commit()
  └─ returns RequestId
```

`bootstrap.py` builds the `InMemorySourceCatalog` from `sources.SOURCES`, the SQLAlchemy engine and
`SqlUnitOfWork`, the system `Clock` and a UUIDv7 `IdGenerator`, then
`CaptureRequest`, exposed as `UseCases.capture_request` typed with the inbound port
`CaptureRequestPort`.

## Decisions

### D1. Two aggregates: `Contact` and `CustomerRequest`

`Contact` (identity = normalized email, mutable: consents) and `CustomerRequest`
(identity = id, immutable fact, references `ContactId`). Consents live inside the
`Contact` aggregate because their invariants (no duplicate active consent per purpose)
are the contact's.
*Alternative*: a single `Lead` entity. Rejected: resubmissions would either overwrite
history or duplicate the person, and actions need a per-submission anchor.

### D2. Email validation in the domain, not with Pydantic `EmailStr`

The `Email` value object owns normalization and a pragmatic syntax check (stdlib only).
The HTTP schema `SubmissionRequest` declares `email: str`; the domain raises `InvalidEmail(DomainError)`,
mapped to `422` by the existing handler.
*Alternative*: `EmailStr` (email-validator, already pulled by `fastapi[standard]`).
Rejected: the rule would live in the adapter and be skipped by future inbound adapters
(CLI import). No DNS/MX check: that is I/O and would make capture slower and flaky.

### D3. Sources declared in Python, one generic route

Sources are domain `Source` objects declared in `src/dispytchr/sources.py`, a
configuration module imported only by `bootstrap.py` (composition root). They are
exposed through the `SourceCatalog` port, implemented by `InMemorySourceCatalog`.

```python
SOURCES = (
    Source(
        id=SourceId("solid-ebook"),
        kind=SourceKind.PUBLIC,
        allowed_origins=("https://les-principes-solid-en-python.fr",),
        consent_wording_version="2026-11-v1",
        rate_limit=RateLimit(max_requests=5, window_seconds=600),
    ),
)
```

- Validation comes for free: mypy checks types and required fields at `make check`;
  value objects (`SourceId`, `RateLimit`) validate in `__post_init__`; the catalog
  rejects duplicate ids when built. A unit test builds the catalog from `SOURCES`, so a
  broken declaration fails in CI, not in production.
- Environment-specific values stay out of the code: `bootstrap.py` appends origins from
  `DISPYTCHR_EXTRA_ALLOWED_ORIGINS` (e.g. `http://localhost:8080` in dev).
- Changing a source means a deploy. Acceptable: single developer, single tenant, and a
  restart would be needed anyway with a configuration file.

*Alternatives*:
- A `sources.toml` file read with `tomllib`. Rejected: needs a parser, runtime
  validation and its tests, for no real gain since a restart is needed anyway.
- One route (router) per source. Rejected: all browser sources share the same payload,
  so routers would be duplicated, and per-source business settings (consent wording,
  actions) would leak into the HTTP adapter. A dedicated inbound adapter per provider
  stays the plan for future webhook sources with provider-specific payloads.
- A `sources` table with an admin API. Rejected for v1: no UI, one source. The
  `SourceCatalog` port makes it a later adapter swap.

### D4. Routing under `/sources/{source_id}/requests`

The prefix keeps source identifiers away from technical routes (`/health`, `/docs`,
`/redoc`, `/openapi.json`), so no reserved-name list is needed.

### D5. HTTP concerns stay in the inbound adapter

Origin check, CORS, rate limiting, honeypot and body size limit are protections of the
HTTP entry point, not business rules, so they live in `adapters/inbound/http`.
- CORS: Starlette `CORSMiddleware` with the union of allowed origins of all public
  sources; the router re-checks the origin against the targeted source (403).
- Rate limiting: in-memory sliding window keyed by `(source_id, client_ip)`. Client IP
  comes from the socket, or from `X-Forwarded-For` only when the proxy is trusted
  (setting `DISPYTCHR_TRUSTED_PROXIES`). Limitation: per process; acceptable with a
  single instance, to revisit with several workers (Redis).
- Honeypot: the router returns `201` with a freshly generated id without calling the use
  case.

### D6. PostgreSQL with SQLAlchemy Core + psycopg 3 + Alembic

The adapter maps domain dataclasses to tables explicitly with SQLAlchemy Core; the ORM
is not used so that domain classes never carry mapping metadata. Alembic manages
migrations. Integration tests run against a real PostgreSQL via testcontainers.
*Alternatives*: raw psycopg (more boilerplate for queries and migrations), SQLAlchemy
ORM with imperative mapping (heavier, implicit lazy loading). Recorded as ADR 0003.

Tables: `contacts(id, email UNIQUE, first_seen_at)`,
`consents(id, contact_id, purpose, granted_at, source_id, request_id, wording_version)`,
`customer_requests(id, contact_id, source_id, received_at, payload JSONB)`.

### D7. HTTP DTO naming: `XRequest` in, `XResponse` out

Every Pydantic model in `adapters/inbound/http/schemas/` is suffixed by its direction,
as `HealthResponse` already is: `SubmissionRequest` (body), `SubmissionResponse` (201),
`ErrorResponse` (`{"detail": str}` for 403, 404, 413, 422, 429). Routers never return a
dict or a `JSONResponse` with ad-hoc content: the status codes and their response models
are declared on the route, so the OpenAPI contract the landing page relies on is
complete. The prefix `Submission` avoids clashing with the domain `CustomerRequest` and
the use case `CaptureRequest`.

### D8. Synchronous use cases

Use cases and ports are synchronous; routers are `def` endpoints run in FastAPI's
threadpool. Keeps async out of the domain and application layers. Revisit only if
throughput requires it.

### D9. Identifiers

UUIDv7 (time-ordered, good index locality) generated through the `IdGenerator` port;
the project requires Python 3.14, so the system adapter calls the standard library
`uuid.uuid7()`.

## Risks / Trade-offs

- **In-memory rate limit is per process** → run a single worker in v1; documented.
- **Honeypot alone is weak against targeted bots** → good enough for a niche landing
  page; a captcha port can be added later without changing the contract.
- **Lowercasing the local part** is not RFC-strict → no real-world provider treats it as
  case-sensitive; dedup matters more.

## Migration Plan

No existing data. Alembic `upgrade head` runs at deploy time. The landing page keeps
using Mailchimp until `add-action-dispatch` is deployed.

## Open Questions

- Public hosting of dispytchr and of PostgreSQL (needed before cutover, not for
  this change).
- Retention period for contacts without consent (to decide before the GDPR register
  entry).
