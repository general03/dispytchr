# dispytchr

[![CI](https://github.com/general03/dispytchr/actions/workflows/ci.yml/badge.svg)](https://github.com/general03/dispytchr/actions/workflows/ci.yml)
[![License: Apache 2.0](https://img.shields.io/badge/License-Apache_2.0-blue.svg)](LICENSE)
![Python](https://img.shields.io/badge/python-3.14-blue)

> **Status: pre-alpha.** Requests are captured and stored; follow-up actions are not
> dispatched yet.

dispytchr captures customer requests — a form submission, an event registration... —
collects the contact's email address, stores it in a knowledge base and dispatches
follow-up actions (sending an email, syncing a CRM, ...).

It is an HTTP API built with [FastAPI](https://fastapi.tiangolo.com/) on a
**hexagonal architecture** (ports & adapters): the business core is isolated from the web
framework and the infrastructure, which plug in from the edges.

## What it does

```
  sources                      dispytchr                         actions
┌──────────────────┐   ┌──────────────────────────────┐   ┌──────────────────┐
│ form submission  │──►│ 1. capture the request       │──►│ email            │
│ event signup     │──►│ 2. extract the email address │──►│ CRM              │
│ ...              │──►│ 3. store it in the knowledge │──►│ ...              │
└──────────────────┘   │    base                      │   └──────────────────┘
                       │ 4. dispatch follow-up actions│
                       └──────────────────────────────┘
```

1. **Capture** — receive a customer request from any source (web form, event
   registration platform, ...).
2. **Collect** — extract and validate the contact's email address.
3. **Store** — insert the contact into a knowledge base, so every request is traceable
   and reusable.
4. **Dispatch** — trigger the follow-up actions configured for that request: send an
   email, create or update a contact in a CRM, and so on.

The hexagonal architecture maps directly onto this flow: each **source** is an inbound
adapter, while the **knowledge base** and each **action** (email, CRM...) are outbound
adapters behind ports. Adding a new source or a new action means writing an adapter,
without touching the business core.

## Running the API

Requires [uv](https://docs.astral.sh/uv/).

```bash
git clone https://github.com/general03/dispytchr.git
cd dispytchr
uv sync

make db-up        # PostgreSQL 17 in Docker on :5432 (requires Docker)
make migrate      # alembic upgrade head
make dev          # development server, auto-reload on :8000
make run          # production mode
```

Then open:

- <http://127.0.0.1:8000/health> — liveness check
- <http://127.0.0.1:8000/docs> — interactive OpenAPI documentation (Swagger UI)
- <http://127.0.0.1:8000/redoc> — ReDoc

## Configuration

Settings are read from the environment by `settings.py`:

| Variable | Default | Purpose |
|----------|---------|---------|
| `DISPYTCHR_DATABASE_URL` | *(required)* | PostgreSQL database, e.g. `postgresql+psycopg://dispytchr:dispytchr@localhost:5432/dispytchr` (also used by `alembic`; the `Makefile` sets this local value) |
| `DISPYTCHR_EXTRA_ALLOWED_ORIGINS` | *(none)* | Comma-separated origins added to every public source, e.g. `http://localhost:8080` in development |
| `DISPYTCHR_TRUSTED_PROXIES` | *(none)* | Comma-separated IPs or CIDR networks allowed to set `X-Forwarded-For` (the reverse proxy) |

Request sources are declared in Python in
[`src/dispytchr/sources.py`](src/dispytchr/sources.py) (checked by mypy, validated at
startup). Changing a source means a deploy.

The rate limiter is in memory: run a **single worker** process.

## Submitting a request

```
POST /sources/{source_id}/requests
Origin: https://les-principes-solid-en-python.fr
Content-Type: application/json

{"email": "alice@example.com", "newsletter_consent": true, "website": ""}
```

| Field | Type | |
|-------|------|-|
| `email` | string, required | normalized (trimmed, lowercased) and validated |
| `newsletter_consent` | boolean, default `false` | `true` only when the visitor ticked the opt-in box |
| `website` | string, optional | honeypot: must stay empty |

| Status | Body | When |
|--------|------|------|
| `201` | `{"request_id": "<uuid>"}` | captured (also returned when the honeypot is filled, without storing anything) |
| `403` | `{"detail": ...}` | `Origin` missing or not allowed for the source |
| `404` | `{"detail": ...}` | unknown source |
| `413` | `{"detail": ...}` | body larger than 4 KiB |
| `422` | `{"detail": ...}` | invalid body or email address |
| `429` | `{"detail": ...}` + `Retry-After` | more than the source's limit (default 5 per IP per 10 minutes) |

Each submission stores the contact (one per normalized email), the request (source,
timestamp, payload) and, when given, the newsletter consent with its proof (purpose,
timestamp, source, request, wording version). Client IP addresses are only used in
memory for rate limiting and never stored.

## Architecture

```
src/dispytchr/
├── domain/              # business model & rules — stdlib only, no I/O
│   ├── model/
│   ├── services/
│   └── errors.py
├── application/         # use cases + ports (typing.Protocol)
│   ├── ports/
│   │   ├── inbound/     # driving ports: what the app offers
│   │   └── outbound/    # driven ports: what the app needs
│   └── use_cases/
├── adapters/            # technology-specific implementations
│   ├── inbound/
│   │   └── http/        # FastAPI: app factory, routers, Pydantic schemas, error mapping
│   └── outbound/        # postgres/ (+ Alembic migrations), in_memory/, system clock & ids
├── bootstrap.py         # composition root: wires adapters to ports
├── settings.py          # settings from DISPYTCHR_* environment variables (read by bootstrap)
├── sources.py           # declared request sources (configuration, read by bootstrap)
└── asgi.py              # ASGI entrypoint: create_app(bootstrap())
```

Dependencies always point inwards; only the composition root (`bootstrap.py`, `asgi.py`)
may import every layer, to plug concrete adapters into the ports. The rule is checked on
every test run by
[`tests/architecture/test_dependency_rule.py`](tests/architecture/test_dependency_rule.py).
Details and rationale: [`docs/architecture.md`](docs/architecture.md) and
[ADR 0001](docs/adr/0001-hexagonal-architecture.md),
[ADR 0002](docs/adr/0002-fastapi-inbound-adapter.md),
[ADR 0003](docs/adr/0003-postgresql-sqlalchemy-core.md).

## Development

```bash
uv sync                          # create the virtualenv with dev dependencies
uv run pre-commit install        # enable git hooks
uv run pytest                    # tests (unit, integration, architecture); Docker needed
                                 # for the PostgreSQL tests (testcontainers)
uv run ruff check . && uv run ruff format --check .
uv run mypy
```

## Contributing

Contributions are welcome — please read [CONTRIBUTING.md](CONTRIBUTING.md) and the
[Code of Conduct](CODE_OF_CONDUCT.md) first. To report a vulnerability, use GitHub's
[private vulnerability reporting](https://github.com/general03/dispytchr/security/advisories/new).

## License

Distributed under the [Apache License 2.0](LICENSE).
