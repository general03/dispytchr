# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added

- Requires Python 3.14: identifiers use the standard library `uuid.uuid7()`.
- Request capture: `POST /sources/{source_id}/requests` stores the contact (one per
  normalized email), every request, and the opt-in newsletter consent with its proof
  (purpose, timestamp, source, request, wording version).
- First source `solid-ebook` (SOLID ebook landing page), declared in
  `src/dispytchr/sources.py`.
- Protection of public sources: `Origin` allowlist (CORS and server-side check, 403),
  per-IP sliding-window rate limit (429 with `Retry-After`), honeypot field `website`,
  4 KiB body limit (413).
- PostgreSQL storage with SQLAlchemy Core, psycopg 3 and Alembic migrations;
  `make db-up`, `make db-down` and `make migrate` for local development.
- Configuration from `DISPYTCHR_DATABASE_URL`, `DISPYTCHR_EXTRA_ALLOWED_ORIGINS` and
  `DISPYTCHR_TRUSTED_PROXIES`.
- ADRs 0001 (hexagonal architecture), 0002 (FastAPI inbound adapter) and 0003
  (PostgreSQL with SQLAlchemy Core).
- Project skeleton following a hexagonal architecture (domain, application, adapters, bootstrap).
- HTTP API built with FastAPI as the inbound adapter: app factory, `GET /health`,
  OpenAPI docs, domain error to HTTP mapping, ASGI entrypoint (`dispytchr.asgi:app`).
- Architecture tests enforcing the dependency rule between layers.
- Tooling: uv, ruff, mypy (strict), pytest, pre-commit, GitHub Actions CI.
- Community files: README, CONTRIBUTING, CODE_OF_CONDUCT, issue and PR templates.

### Changed

- Request validation errors are answered as `422 {"detail": "<message>"}`, like domain
  errors.
- `create_app` also receives the source catalog, the id generator and the HTTP settings;
  `bootstrap()` returns an `Application` holding them with the use cases.

### Privacy

- Emails and newsletter consents are now stored. Consent is opt-in only and provable.
  Client IP addresses are used in memory for rate limiting and never persisted.

[Unreleased]: https://github.com/general03/dispytchr/commits/main
