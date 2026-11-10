## Why

The SOLID ebook landing page (https://les-principes-solid-en-python.fr) sends visitor
emails straight to Mailchimp through a JSONP call. The contact list therefore lives in a
third-party tool, consent is bundled with the download (no checkbox, footer says signing
up means accepting emails), and there is no record of who asked for what and when.

dispytchr must become the single entry point for customer requests: it captures each
submission, keeps the contact in our own knowledge base with provable consent, and only
then triggers follow-up actions (next change: `add-action-dispatch`).

## What Changes

- New public endpoint `POST /sources/{source_id}/requests` accepting
  `{"email", "newsletter_consent", "website"}` from a browser.
- Sources are declared in Python (`src/dispytchr/sources.py`, type-checked by mypy) and
  served by a single generic route; the first one is `solid-ebook`, of kind `public`
  (called from a browser, no secret).
- Protection of public sources: `Origin` allowlist (CORS + server-side check), per-IP
  rate limiting, honeypot field `website`.
- Domain model: `Email` value object, `Contact` aggregate (one per normalized email),
  `CustomerRequest` aggregate (one per submission, immutable), `Consent` attached to the
  contact with its proof.
- PostgreSQL storage behind outbound ports, with schema migrations.
- Successful capture answers `201 Created` with the request id. No action is dispatched
  yet.

## Capabilities

### New Capabilities

- `request-capture`: receiving a customer request from a declared source over HTTP,
  validating and protecting the entry point, and answering the caller.
- `contact-store`: the knowledge base of contacts, their requests and their consents.

### Modified Capabilities

None (first change).

## Impact

- **Layers**: domain (new model), application (use case `CaptureRequest`, ports),
  inbound HTTP adapter (router, schemas, CORS, rate limiting), new outbound PostgreSQL
  adapter, `bootstrap.py`.
- **New ports**: `UnitOfWork` (exposes `contacts: ContactRepository` and
  `requests: CustomerRequestRepository`), `Clock`, `IdGenerator`.
- **New dependencies**: `sqlalchemy` (Core, not ORM) and `psycopg[binary]` for the
  PostgreSQL adapter; `alembic` for migrations; dev: `testcontainers[postgres]` for
  integration tests. Justified in design.md.
- **GDPR**: we start storing emails and newsletter consents. Consent is opt-in only
  (checkbox unchecked by default on the landing page), recorded with purpose, timestamp,
  source, request and wording version. IP addresses are used in memory for rate limiting
  and never persisted.
- **Out of scope**: sending the ebook and any other action (`add-action-dispatch`);
  webhook sources with secret authentication and payload mapping; `Idempotency-Key`;
  Mailchimp import (`add-contact-import`); Substack sync; data retention policy and
  erasure endpoint; the landing page cutover (done after `add-action-dispatch`).
