# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Security

- **Breaking**: the API docs (`/openapi.json`, `/docs`, `/redoc`) are no longer served by
  default: set `DISPYTCHR_API_DOCS=true` to serve them. `make dev` and `make local` turn them on.
- Docker image: Debian security updates are applied at build time, and pip is removed from
  the runtime image (its bundled urllib3, msgpack and setuptools had known CVEs).

### Added

- Server sources: a source of kind `server` is called from an application's backend,
  which sends `Authorization: Bearer <key>` instead of an `Origin`. The source declares
  only the key's SHA-256 (`key_sha256`). A missing or wrong key gets the new status `401`;
  `public` sources are unchanged.
- Team notification: a source can declare a `NotificationAction`, which posts
  `New request on <source id> (newsletter: yes|no)` to a Slack channel through an incoming
  webhook (`DISPYTCHR_SLACK_WEBHOOK_URL`) for every captured request. It runs in the
  worker, is retried and recorded like an email action, and holds no personal data. The
  application does not start when a source declares one and the webhook is not set.
- Newsletter export: `dispytchr-export-newsletter` lists, as CSV (header `email,source`),
  the contacts with an active newsletter consent and the source that first granted it, for a newsletter platform that imports
  lists (such as Substack). `--since YYYY-MM-DD` or `--last-days N` keep the consents
  granted or renewed in that period; `--send-to ADDRESS` emails the file as an attachment
  instead of writing it to standard output, so a scheduled job can run it.
  `make export-newsletter [SINCE=…] [LAST_DAYS=…] [SEND_TO=…]` runs it locally. Logs give
  the number of contacts, never an address. Addresses starting with `=`, `+` or `-` are
  left out, so a spreadsheet does not run them as formulas.
- Emails may carry attachments (`OutgoingEmail.attachments`).
- Observability with OpenTelemetry: one trace per request (with spans for SQL statements,
  actions and email sends), metrics (captured requests, action attempts per outcome,
  action duration, HTTP request duration per route and status code) and log records at
  start-up (where emails go), per capture, action attempt, email accepted by the SMTP
  server and unhandled error, linked to their trace. Logs always go to
  standard error; everything is exported over OTLP/HTTP only when
  `OTEL_EXPORTER_OTLP_ENDPOINT` is set (standard `OTEL_*` variables, e.g. for SigNoz). No
  IP address, email, request body, header value or exception message is reported.
- ADR 0004 (OpenTelemetry observability).
- `make` targets load the settings of a git-ignored `.env` file (or `ENV_FILE=path`).
- Action dispatch: each source declares the actions to run once a request is captured. Every attempt is recorded (`succeeded`, `failed` with an
  error summary, or `skipped`) in the new `action_attempts` table (migration `0002`).
- Email action sent over SMTP (stdlib `smtplib`, STARTTLS or SSL, timeout), with
  text and HTML templates. Each email action has a per-contact cooldown.
- Configuration from `DISPYTCHR_SMTP_HOST`, `_PORT`, `_USERNAME`, `_PASSWORD`,
  `_SECURITY`, `_FROM` and `_TIMEOUT`; Mailpit for local development, used by `make dev`.
- Your own configuration stays outside the repository: `DISPYTCHR_SOURCES_MODULE` names
  the module that declares your sources, `DISPYTCHR_TEMPLATES_DIR` the directory of your
  email templates. Both are required; dispytchr ships an example of both
  (`example-signup`, `welcome`), used by `make dev`.
- Requires Python 3.14: identifiers use the standard library `uuid.uuid7()`.
- Request capture: `POST /sources/{source_id}/requests` stores the contact (one per
  normalized email), every request, and the opt-in newsletter consent with its proof
  (purpose, timestamp, source, request, wording version).
- Protection of public sources: `Origin` allowlist (CORS and server-side check, 403),
  per-IP sliding-window rate limit (429 with `Retry-After`), honeypot field `website`,
  4 KiB body limit (413).
- PostgreSQL storage with SQLAlchemy Core, psycopg 3 and Alembic migrations;
  `make migrate` for local development.
- `compose.yml` with PostgreSQL (data kept in a volume) and Mailpit for local
  development (`docker compose up -d --wait`).
- `Dockerfile` (non-root, dependencies from `uv.lock`) and `make local`, which runs
  PostgreSQL, Mailpit and dispytchr in Compose after the migrations; `make logs` follows
  the app's logs, `make request EMAIL=... [CONSENT=true] [PROD=true]` (`scripts/send-request.sh`)
  sends a request to the local app, or to `PROD_URL`, `make clear-cooldown [EMAIL=...]` (`scripts/clear-cooldown.sh`)
  clears the cooldown in the local database for testing, and `make down` stops them.
  Your own sources go in a git-ignored `compose.override.yml`.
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

- `Source` fields are passed by name only (`Source(id=..., kind=...)`), and
  `allowed_origins` is now optional (required for `public` sources only). A sources
  module that passed them by position must name them.

- An unhandled error still answers a plain `500 Internal Server Error`, and is now logged
  with its exception type and stack frames, never its message.
- `make dev` and `make run` start `uvicorn` with `--no-access-log`, as the access log
  wrote the client IP. If you run the server with your own command, add `--no-access-log`.
- **Breaking**: `POST /sources/{source_id}/requests` answers `201` as soon as the request
  is stored, and never `503` any more. The actions are queued in the same transaction
  (new `pending_actions` table, migration `0003`) and run by a separate worker process,
  `dispytchr-worker` (`--once` to run the due actions and exit, for a scheduler). A failed
  try is retried up to 5 times (after 1, 2, 4 and 8 minutes). Without a running worker, no
  email is sent. `make worker` runs it locally; `make local` starts it in Docker.
- Observability: action and email spans come from the worker; each failed try that will
  be retried writes an `action try failed` warning.
- ADR 0005 (asynchronous action dispatch).
- The application does not start if an action references an unknown email template or
  misses a parameter of its template.
- Request validation errors are answered as `422 {"detail": "<message>"}`, like domain
  errors.
- `create_app` also receives the source catalog, the id generator and the HTTP settings;
  `bootstrap()` returns an `Application` holding them with the use cases.

### Privacy

- Emails and newsletter consents are now stored. Consent is opt-in only and provable.
  Client IP addresses are used in memory for rate limiting and never persisted.
- An email action sends a transactional message requested by the visitor, with or
  without newsletter consent. Action attempts store neither the address nor the message
  body. The per-contact cooldown stops the form from being used to flood someone else's
  mailbox.
- Telemetry holds identifiers only (request, source, action). Client addresses, headers,
  exception messages and SQL values are removed before export, and the server no longer
  writes an access log with client IPs.

[Unreleased]: https://github.com/general03/dispytchr/commits/main
