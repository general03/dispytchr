# dispytchr

[![CI](https://github.com/general03/dispytchr/actions/workflows/ci.yml/badge.svg)](https://github.com/general03/dispytchr/actions/workflows/ci.yml)
[![License: Apache 2.0](https://img.shields.io/badge/License-Apache_2.0-blue.svg)](LICENSE)
![Python](https://img.shields.io/badge/python-3.14-blue)

> **Status: pre-alpha.** Requests are captured and stored; the only action so far sends
> an email over SMTP.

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

docker compose up -d --wait   # PostgreSQL 17 on :5432 and Mailpit (SMTP on :1025,
                              # web UI on http://localhost:8025), requires Docker
make migrate      # alembic upgrade head
make dev          # development server, auto-reload on :8000
make worker       # runs the queued actions: emails sent to Mailpit
make export-newsletter   # contacts with a newsletter consent, as CSV (see below)
make run          # production mode (uvicorn, no access log)
```

The API stores each request and queues its actions; the worker (`dispytchr-worker`) runs
them in a separate process and retries the failed ones. **Without a worker, no email
leaves.** In production, run it next to the API with the same settings, either:

- as a long-running process: `dispytchr-worker` (polls every 2 seconds, stops after the
  current action on `SIGTERM` or `SIGINT`; several workers may run at once), or
- from a scheduler, every minute: `dispytchr-worker --once` (runs the due actions, then
  exits).

See [ADR 0005](docs/adr/0005-asynchronous-action-dispatch.md).

Or run everything in Docker: `make local` builds the image from the `Dockerfile`, starts
PostgreSQL and Mailpit, applies the migrations, then serves dispytchr on
<http://127.0.0.1:8000> with the example source and starts the worker. `make down` stops it all; the database
stays in a volume until `docker compose down -v`.

Then open:

- <http://127.0.0.1:8000/health> — liveness check
- <http://127.0.0.1:8000/docs> — interactive OpenAPI documentation (Swagger UI)
- <http://127.0.0.1:8000/redoc> — ReDoc

The API docs are served only when `DISPYTCHR_API_DOCS=true`, which `make dev` and
`make local` set. Leave it unset in production.

## Configuration

Settings are read from the environment by `settings.py`. With `make`, you can also put them
in a `.env` file at the root of the repository (git-ignored), one `NAME=value` per line:

```dotenv
PYTHONPATH=/path/to/my_config
DISPYTCHR_SOURCES_MODULE=my_config.sources
DISPYTCHR_TEMPLATES_DIR=/path/to/my_config/templates
```

`make` reads this file itself, so write values without quotes, write `$` as `$$`, and keep
`#` out of values (it starts a comment). Values in `.env` win over the shell environment;
`make dev NAME=value` wins over `.env`. `ENV_FILE=path` reads another file.

| Variable | Default | Purpose |
|----------|---------|---------|
| `DISPYTCHR_DATABASE_URL` | *(required)* | PostgreSQL database, e.g. `postgresql+psycopg://dispytchr:dispytchr@localhost:5432/dispytchr` (also used by `alembic`; the `Makefile` sets this local value) |
| `DISPYTCHR_EXTRA_ALLOWED_ORIGINS` | *(none)* | Comma-separated origins added to every `public` source, e.g. `http://localhost:8080` in development |
| `DISPYTCHR_API_DOCS` | `false` | `true` serves `/openapi.json`, `/docs` and `/redoc` (`make dev` and `make local` turn it on); keep it off in production |
| `DISPYTCHR_TRUSTED_PROXIES` | *(none)* | Comma-separated IPs or CIDR networks allowed to set `X-Forwarded-For` (the reverse proxy) |
| `DISPYTCHR_SMTP_HOST` | *(required)* | SMTP server used by email actions (`make dev` uses the local Mailpit) |
| `DISPYTCHR_SMTP_FROM` | *(required)* | Sender address, e.g. `Example <hello@example.org>`; its domain is also used for the `Message-ID` |
| `DISPYTCHR_SMTP_PORT` | `587` | SMTP port |
| `DISPYTCHR_SMTP_SECURITY` | `starttls` | `starttls`, `ssl` (implicit TLS, usually port 465), or `none` (plain text, local Mailpit only) |
| `DISPYTCHR_SMTP_USERNAME`, `DISPYTCHR_SMTP_PASSWORD` | *(none)* | SMTP login, skipped when the username is empty |
| `DISPYTCHR_SMTP_TIMEOUT` | `10` | Seconds before an SMTP exchange is abandoned and the attempt recorded as failed |
| `DISPYTCHR_SLACK_WEBHOOK_URL` | *(none)* | Slack incoming webhook (`https` only) where notification actions post; required as soon as a source declares one. A secret: anyone with it can post in the channel |
| `DISPYTCHR_SOURCES_MODULE` | *(required)* | Importable Python module whose `SOURCES` tuple declares your sources (`make dev` uses the example `dispytchr.sources`) |
| `DISPYTCHR_TEMPLATES_DIR` | *(required)* | Directory of your email templates (`make dev` uses the example in `src/dispytchr/adapters/outbound/email/templates`) |

### Your sources and templates

dispytchr ships an example source (`example-signup`, which sends a `welcome` email), served
by `make dev`. Keep your own configuration outside the repository, so you never fork the
code:

```
my_config/
├── my_config/__init__.py
├── my_config/sources.py     # SOURCES = (Source(...), ...), see src/dispytchr/sources.py
└── templates/
    ├── welcome.txt          # starts with a "Subject: ..." line, then an empty line
    └── welcome.html
```

```bash
PYTHONPATH=/path/to/my_config \
DISPYTCHR_SOURCES_MODULE=my_config.sources \
DISPYTCHR_TEMPLATES_DIR=/path/to/my_config/templates \
make dev
```

With `make local`, put your configuration in a `compose.override.yml` next to `compose.yml`
(git-ignored, merged by Compose). Mounting the directory at the same path lets the
container use the paths of your `.env`:

```yaml
services:
  app:
    environment:
      PYTHONPATH: ${PYTHONPATH}
      DISPYTCHR_SOURCES_MODULE: ${DISPYTCHR_SOURCES_MODULE}
      DISPYTCHR_TEMPLATES_DIR: ${DISPYTCHR_TEMPLATES_DIR}
    volumes:
      - ${PYTHONPATH}:${PYTHONPATH}:ro
```

Sources are Python (checked by mypy when you run it on your module) and are validated at
startup: duplicate ids, an action name used by two sources, an action whose template is
missing, or a placeholder (`$name`) without a parameter stops the application. Changing
a source means a restart. When the wording of a consent checkbox changes, bump the
source's `consent_wording_version`.

The rate limiter is in memory: run a **single worker** process.

### Sources called from a backend

A `public` source is called from a web page and checked by its `Origin`. When the
request comes from your application's backend instead (for example a signed-in user who
turns on the newsletter in their settings), declare a `server` source: the backend proves
itself with a secret key, and the sources module holds only the key's SHA-256, so it can
be committed.

```bash
python -c "import secrets; print(secrets.token_urlsafe(32))"   # the key: give it to the backend only
printf %s "$KEY" | sha256sum                                    # its hash: put it in the source
```

```python
Source(
    id=SourceId("my-app"),
    kind=SourceKind.SERVER,
    key_sha256="e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
    consent_wording_version="v1",
    rate_limit=RateLimit(max_requests=100, window_seconds=600),
)
```

The backend sends `Authorization: Bearer <key>` with the usual body, and no `Origin`. A
`server` source has no allowed origins and ignores `DISPYTCHR_EXTRA_ALLOWED_ORIGINS`, so
no browser can call it. All its requests come from the backend's address, so its rate
limit counts them together: set one that fits the backend's traffic. The backend must
send `newsletter_consent: true` only when its user ticked an opt-in box, and the
source's `consent_wording_version` names the wording of that box. To change the key,
put the new hash in the source and restart.

### Notifying your team on Slack

A source can also declare a `NotificationAction`, which posts one line to a Slack channel
for each captured request:

```python
from dispytchr.domain.model.action import EmailAction, NotificationAction

actions=(
    EmailAction(name="send-welcome", ...),
    NotificationAction(name="notify-team"),
),
```

1. In Slack, create an app with an **incoming webhook** for the channel
   (*Features* → *Incoming Webhooks* → *Add New Webhook*).
2. Set `DISPYTCHR_SLACK_WEBHOOK_URL` to the webhook URL, then add the action to your
   sources (the other order stops the application at start-up).

The message is `New request on <source id> (newsletter: yes)` (or `no`): "yes" when this
request gave the newsletter consent. It never holds the contact's email address nor any
other field of the form, so no personal data reaches Slack. Every request is notified,
a resubmission included (no cooldown). Like an email, the notification runs in the
worker and is retried when Slack does not accept it.

## Observability

dispytchr reports traces, metrics and logs with [OpenTelemetry](https://opentelemetry.io/).
Logs always go to standard error, one `key=value` line per record (with `make local`, the
app runs in the background: follow them with `make logs`). Traces, metrics and
logs are also sent to your observability backend (SigNoz, Grafana, Jaeger...) over
**OTLP/HTTP**, but only when `OTEL_EXPORTER_OTLP_ENDPOINT` is set.

Configuration uses the standard OpenTelemetry variables, read by the OpenTelemetry SDK:

| Variable | Default | Purpose |
|----------|---------|---------|
| `OTEL_EXPORTER_OTLP_ENDPOINT` | *(none: no export)* | Base URL of the OTLP/HTTP receiver, e.g. `http://localhost:4318` |
| `OTEL_EXPORTER_OTLP_HEADERS` | *(none)* | Headers sent with each export, e.g. an access key |
| `OTEL_SERVICE_NAME` | `dispytchr` | Service name shown in the backend |
| `OTEL_RESOURCE_ATTRIBUTES` | *(none)* | Extra attributes, e.g. `deployment.environment=prod` |
| `OTEL_TRACES_SAMPLER`, `OTEL_TRACES_SAMPLER_ARG` | always on | Trace sampling |
| `OTEL_SDK_DISABLED` | `false` | `true` turns export off even when the endpoint is set |

Only OTLP over HTTP/protobuf is supported: `OTEL_EXPORTER_OTLP_PROTOCOL=grpc` is not.
Per-signal endpoints (`OTEL_EXPORTER_OTLP_TRACES_ENDPOINT`...) can override the base one,
but not replace it: set without `OTEL_EXPORTER_OTLP_ENDPOINT`, they stop the application at
start-up. The HTTP metrics use the stable OpenTelemetry names, so dispytchr adds `http` to
`OTEL_SEMCONV_STABILITY_OPT_IN` unless you set `http` or `http/dup` there.

Self-hosted [SigNoz](https://signoz.io/), receiving OTLP/HTTP on port 4318:

```bash
OTEL_EXPORTER_OTLP_ENDPOINT=http://localhost:4318 make dev
```

SigNoz Cloud (use the ingestion URL and key of your account):

```bash
OTEL_EXPORTER_OTLP_ENDPOINT=https://ingest.<region>.signoz.cloud:443 \
OTEL_EXPORTER_OTLP_HEADERS=signoz-ingestion-key=<your-key> \
make run
```

What dispytchr reports:

| Name | Kind | Attributes |
|------|------|------------|
| `POST /sources/{source_id}/requests` | span | route, method, status code; child spans for each SQL statement, action and email send (`/health` is not traced) |
| `action <name>` | span | `dispytchr.action.name`, `dispytchr.action.template` (email actions only); error status with the summary when the action fails |
| `email send` | span | none; error status with the summary (e.g. `smtp timeout`) |
| `http.server.request.duration` | histogram (s) | `http.route`, `http.request.method`, `http.response.status_code` (counts the `429` answers too) |
| `dispytchr.requests.captured` | counter | `dispytchr.source.id` |
| `dispytchr.action.attempts` | counter | `dispytchr.source.id`, `dispytchr.action.name`, `dispytchr.action.outcome` (`succeeded`, `failed`, `skipped`) |
| `dispytchr.action.duration` | histogram (s) | `dispytchr.action.name`, `dispytchr.action.outcome` |
| log records | logs | one at start-up (`info`: source ids, SMTP server, security, `telemetry_export`), one per capture (`info`), per action attempt (`info`, or `warning` when it fails), per email accepted by the SMTP server (`info`, with the server) and per unhandled error (`error`), with `request_id`, `source_id`, `action_name`, `outcome`, `error_summary` and the trace id |

No personal data is reported: no IP address, email address, request body, header value
or exception message, whatever the instrumentation libraries record by default. An
unhandled error is logged with its exception type and stack frames only. SQL statements
carry placeholders, never the values.

`make dev` and `make run` start uvicorn with `--no-access-log`, because the access log
writes the client IP. If you start the server with your own command, add
`--no-access-log` too.

## Submitting a request

```
POST /sources/{source_id}/requests
Origin: https://www.example.org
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
| `201` | `{"request_id": "<uuid>"}` | captured, its actions queued (also returned when the honeypot is filled, without storing anything) |
| `401` | `{"detail": ...}` + `WWW-Authenticate: Bearer` | `server` source: `Authorization: Bearer <key>` missing or wrong |
| `403` | `{"detail": ...}` | `public` source: `Origin` missing or not allowed |
| `404` | `{"detail": ...}` | unknown source |
| `413` | `{"detail": ...}` | body larger than 4 KiB |
| `422` | `{"detail": ...}` | invalid body or email address |
| `429` | `{"detail": ...}` + `Retry-After` | more than the source's limit (default 5 per IP per 10 minutes) |

Each submission stores the contact (one per normalized email), the request (source,
timestamp, payload) and, when given, the newsletter consent with its proof (purpose,
timestamp, source, request, wording version). Client IP addresses are only used in
memory for rate limiting and never stored.

The source's actions are queued with the capture, in the same transaction, and the
worker runs them a few seconds later, in the declared order. A failed try is retried up
to 5 times (after 1, 2, 4 and 8 minutes). Each action ends recorded as `succeeded`,
`failed` (after its last try, with a short error summary such as `smtp timeout`) or
`skipped`, without the address or the message body. An email
action is skipped when the contact already received it successfully within its cooldown
(e.g. 1 hour); the answer is still `201`, so it does not reveal whether
an address is known.

## Exporting the newsletter contacts

Some newsletter platforms (Substack, for one) have no API to add a subscriber, but import
a CSV list. `dispytchr-export-newsletter` lists the contacts with an active newsletter
consent, one per line after the header `email,source`, ordered by their first consent:
the address, then the id of the source that first granted the consent (a renewal from
another source does not change it).
An address starting with `=`, `+` or `-` is left out: a spreadsheet would read it as a
formula. It reads only: nothing is stored or changed.

```bash
make export-newsletter                          # every consenting contact, on standard output
make export-newsletter SINCE=2026-12-01         # consent granted or renewed on or after that day (UTC)
make export-newsletter LAST_DAYS=7              # ... in the last 7 days
make export-newsletter SEND_TO=owner@example.org   # emailed as an attachment
```

Like `make worker`, `make export-newsletter` sends to the local Mailpit unless
`DISPYTCHR_SMTP_*` are set (in `.env`, for example).

The command itself takes the same options: `--since YYYY-MM-DD` or `--last-days N` (not both),
and `--send-to ADDRESS`, which emails the CSV through the configured SMTP server instead
of writing it, with the number of contacts and the period in the subject. The email is
sent even when nobody is listed. Logs give the number of contacts, never an address. An
invalid option stops the command before anything is read; an email refused by the SMTP
server ends it with status 1 and a short summary such as `smtp timeout`.

Where nobody can open a shell next to dispytchr (a serverless container with a private
database, for example), run it as a scheduled job with the image and settings of the API,
for example weekly: `dispytchr-export-newsletter --last-days 7 --send-to <your address>`.
If a run fails, run it again with `--since` the day of the last successful run.

The file holds personal data: send it only to yourself, import it (in Substack:
Subscribers, Import), then delete the file and the email. Name the newsletter platform in
your privacy notice and in the consent wording (and bump `consent_wording_version` when the
wording changes). Unsubscribing happens in the newsletter platform and is not synced back;
a contact listed again has consented again.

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
│   ├── services/        # application services, e.g. EmailActionExecutor (templates → EmailSender)
│   └── use_cases/
├── adapters/            # technology-specific implementations
│   ├── inbound/
│   │   ├── http/        # FastAPI: app factory, routers, Pydantic schemas, error mapping
│   │   ├── newsletter_export/  # dispytchr-export-newsletter command line
│   │   └── worker/      # worker loop: polling, --once, stop signals
│   └── outbound/        # postgres/ (+ Alembic migrations), email/ (SMTP + templates), slack/,
│                        # in_memory/, telemetry/ (OpenTelemetry), system clock & ids
├── bootstrap.py         # composition root: wires adapters to ports
├── settings.py          # settings from DISPYTCHR_* environment variables (read by bootstrap)
├── sources.py           # example request sources (used by `make dev`)
├── asgi.py              # ASGI entrypoint: create_app(bootstrap())
├── worker.py            # dispytchr-worker entrypoint: run_worker(bootstrap())
└── export_newsletter.py # dispytchr-export-newsletter entrypoint
```

### Use case or application service?

| | Use case (`application/use_cases/`) | Application service (`application/services/`) |
|---|---|---|
| Called by | an inbound adapter (HTTP route, later a CLI or a worker) | a use case, through an outbound port or directly |
| Port | implements an **inbound** port, exposed on `UseCases` | usually implements an **outbound** port, on top of other outbound ports |
| Answers | one thing the outside world asks for: one verb (`CaptureRequest`) | one step a use case needs, without saying how it is done |
| Transaction | opens its units of work and decides when to `commit()` | never opens a unit of work, never commits |
| Calls other use cases | never | never |
| Example | `CaptureRequest`: store the request, then run its actions | `EmailActionExecutor`: run an email action (template → `EmailSender`) |

How to choose:

1. Something outside calls it (a route, a command, a message)? **Use case.**
2. A use case needs it, and it combines other ports or holds logic that stays the same
   whatever the technology (filling a template, choosing what to send)? **Application
   service.** If the use case should not know how it is done, put an outbound port in front
   of it, as `ActionDispatcher` does.
3. It is a business rule that needs no port at all (no storage, no clock, no sending)?
   It belongs to the **domain** (`domain/model/`, or `domain/services/` when it spans several
   aggregates).
4. It talks to a technology (SQL, SMTP, files, HTTP)? **Outbound adapter**, behind a port.

Signs you picked wrong: a service that commits, or that an adapter calls directly, is a
use case. A use case that no adapter calls is a service.
More in [`docs/architecture.md`](docs/architecture.md#application-services).

Dependencies always point inwards; only the composition root (`bootstrap.py`, `asgi.py`)
may import every layer, to plug concrete adapters into the ports. The rule is checked on
every test run by
[`tests/architecture/test_dependency_rule.py`](tests/architecture/test_dependency_rule.py).
Details and rationale: [`docs/architecture.md`](docs/architecture.md) and
[ADR 0001](docs/adr/0001-hexagonal-architecture.md),
[ADR 0002](docs/adr/0002-fastapi-inbound-adapter.md),
[ADR 0003](docs/adr/0003-postgresql-sqlalchemy-core.md),
[ADR 0004](docs/adr/0004-opentelemetry-observability.md),
[ADR 0005](docs/adr/0005-asynchronous-action-dispatch.md).

## Development

```bash
uv sync                          # create the virtualenv with dev dependencies
uv run pre-commit install        # enable git hooks
uv run pytest                    # tests (unit, integration, architecture); Docker needed
                                 # for the PostgreSQL and Mailpit tests (testcontainers)
uv run pytest --ignore=tests/integration/adapters/postgres \
  --ignore=tests/integration/adapters/email     # without Docker
uv run ruff check . && uv run ruff format --check .
uv run mypy
```

To send a request like a form would, to the local app (`make local` or `make dev`) by
default:

```bash
make request EMAIL=alice@example.com                # without newsletter consent
make request EMAIL=alice@example.com CONSENT=true   # with newsletter consent
make request EMAIL=alice@example.com PROD=true      # to production, at PROD_URL
```

It runs `scripts/send-request.sh` and prints the answer and its HTTP status. It uses the
example source by default; for your own, set `SOURCE` and an `ORIGIN` allowed for it, on
the command line or in `.env`, with `PROD_URL` (your production API, no trailing slash).
In production the request is real: it is stored and its actions are queued. Locally,
the email reaches Mailpit only if a worker runs (`make local` starts one, or `make
worker`).

An email action is not run again for a contact within its cooldown (the protection
against repeated submissions). To test again right away with the same address, clear its
cooldown in the **local** database (Compose's PostgreSQL, never another one):

```bash
make clear-cooldown EMAIL=alice@example.com   # one address
make clear-cooldown                           # every contact
```

Both run `scripts/clear-cooldown.sh`, which you can also call directly. It starts the
database if it is stopped, and deletes only the successful attempts, the ones that start
a cooldown.

## Contributing

Contributions are welcome — please read [CONTRIBUTING.md](CONTRIBUTING.md) and the
[Code of Conduct](CODE_OF_CONDUCT.md) first. To report a vulnerability, use GitHub's
[private vulnerability reporting](https://github.com/general03/dispytchr/security/advisories/new).

## License

Distributed under the [Apache License 2.0](LICENSE).
