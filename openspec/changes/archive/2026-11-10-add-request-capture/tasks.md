## 1. Decisions

- [x] 1.1 Write ADR 0001 (hexagonal architecture) and ADR 0002 (FastAPI inbound adapter) already linked from README.md
- [x] 1.2 Write ADR 0003 (PostgreSQL with SQLAlchemy Core, psycopg 3 and Alembic)

## 2. Domain

- [x] 2.1 `Email` value object with normalization and validation, raising `InvalidEmail(DomainError)` (unit tests: valid, normalized, each rejection rule, 254-char limit)
- [x] 2.2 Identifiers `ContactId`, `RequestId`, `ConsentId` and `SourceId` (lowercase letters, digits, hyphens)
- [x] 2.3 `Contact` aggregate with `new()` and `record_newsletter_consent()` keeping one active consent per purpose and appending proofs (unit tests)
- [x] 2.4 `CustomerRequest` immutable aggregate with `receive()` (unit tests)
- [x] 2.5 `Source` model (kind, allowed origins, consent wording version) and `RateLimit` value object validating in `__post_init__`, plus `UnknownSource(DomainError)` (unit tests)

## 3. Application

- [x] 3.1 Outbound ports: `SourceCatalog`, `ContactRepository`, `CustomerRequestRepository`, `UnitOfWork`, `Clock`, `IdGenerator`
- [x] 3.2 Inbound port `CaptureRequestPort` and `IncomingCustomerRequest` / result types
- [x] 3.3 In-memory fakes of all outbound ports in `tests/unit/fakes.py`
- [x] 3.4 `CaptureRequest` use case: new contact, returning contact, consent given / not given / not withdrawn, unknown source, invalid email, rollback on failure (unit tests with fakes)
- [x] 3.5 Expose `capture_request` on `UseCases`
- [x] 3.6 Concurrent creation of the same contact: `ContactRepository.save` raises `ContactAlreadyExists`, the use case retries once (unit test with fakes, integration test on PostgreSQL)

## 4. Outbound adapters

- [x] 4.1 Add dependencies `sqlalchemy`, `psycopg[binary]`, `alembic`; dev `testcontainers[postgres]`; update `uv.lock`
- [x] 4.2 `InMemorySourceCatalog` rejecting duplicate ids and merging extra allowed origins (unit tests)
- [x] 4.3 SQLAlchemy table definitions and the initial Alembic migration
- [x] 4.4 `SqlUnitOfWork`, `SqlContactRepository`, `SqlCustomerRequestRepository` (integration tests on PostgreSQL via testcontainers, marked `integration`)
- [x] 4.5 `SystemClock` and `UuidV7Generator`

## 5. HTTP inbound adapter

- [x] 5.1 Pydantic schemas following the `XRequest` / `XResponse` convention: `SubmissionRequest` (body), `SubmissionResponse` (201) and `ErrorResponse` (`{"detail"}`, reused by the existing `DomainError` handler and the 403/404/413/429 answers); every route declares them in `response_model` / `responses` so OpenAPI documents each status
- [x] 5.2 Router `POST /sources/{source_id}/requests`: maps `UnknownSource` to 404 and `InvalidEmail` to 422, 4 KiB body limit (413)
- [x] 5.3 CORS middleware built from the source catalog, plus per-source origin check (403)
- [x] 5.4 In-memory sliding-window rate limiter keyed by source and client IP, trusted-proxy setting, 429 with `Retry-After`
- [x] 5.5 Honeypot: 201 without calling the use case
- [x] 5.6 Integration tests with `TestClient` over `create_app(fakes)` covering every scenario of `specs/request-capture`

## 6. Wiring and documentation

- [x] 6.1 `bootstrap.py`: settings from environment (`DISPYTCHR_DATABASE_URL`, `DISPYTCHR_EXTRA_ALLOWED_ORIGINS`, `DISPYTCHR_TRUSTED_PROXIES`), build adapters and `CaptureRequest`
- [x] 6.2 `src/dispytchr/sources.py` declaring the `example-signup` source, imported only by `bootstrap.py`, with a unit test building the catalog from `SOURCES`; `make db-up` / `make migrate` targets with a PostgreSQL container for local dev
- [x] 6.3 Allow `dispytchr.sources` in `tests/architecture/test_dependency_rule.py` as part of the composition root (may import `domain` only; nothing but `bootstrap` may import it)
- [x] 6.4 Update README.md (endpoint, configuration), docs/architecture.md (aggregates, ports), CHANGELOG.md
- [x] 6.5 Check that `tests/architecture/test_dependency_rule.py` passes with only the change of 6.3
- [x] 6.6 `make check` green
