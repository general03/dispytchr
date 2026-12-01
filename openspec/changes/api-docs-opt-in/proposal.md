## Why

FastAPI serves `/openapi.json`, `/docs` and `/redoc` by default. In production they list
every route of dispytchr to anyone, while only the person running it needs them, and
locally. Serving them should be a choice.

## What Changes

- New setting `DISPYTCHR_API_DOCS` (`true` or `false`, default `false`). Off, the three
  routes answer `404`; on, they are served as before.
- `make dev` and `make local` turn it on, so the docs stay one click away in development.
- An invalid value (e.g. `yes`) stops the application at start-up, like the other settings.

This hides the docs, it does not protect the API: the routes stay in the open source
repository and in the pages that call them. Origin checks, rate limiting, the honeypot and
the body size limit remain what protects the endpoint.

## Capabilities

### New Capabilities

- `api-documentation`: when dispytchr serves its OpenAPI schema and documentation pages.

### Modified Capabilities

None. The request submission contract does not change.

## Impact

- Layers: HTTP inbound adapter (`create_app`, `HttpSettings`), `settings.py` and the wiring
  in `bootstrap.py`. No port, domain or use case change.
- Dependencies: none.
- GDPR: none. No personal data is read, stored or exposed differently.
- Out of scope: protecting the docs behind authentication.
