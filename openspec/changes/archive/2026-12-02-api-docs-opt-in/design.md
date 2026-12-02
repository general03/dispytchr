## Context

FastAPI serves the OpenAPI schema and its two pages unless `create_app` tells it not to.
Only the HTTP inbound adapter knows about them.

## Decisions

### D1. One setting, read like the others

`DISPYTCHR_API_DOCS` is read by `settings.py` (`Settings.api_docs`), passed by
`bootstrap.py` to `HttpSettings.api_docs`, and `create_app` sets `openapi_url`, `docs_url`
and `redoc_url` to `None` when it is off. No port or use case is involved. Only `true` and
`false` are accepted, so a typo stops the application instead of silently publishing or
hiding the docs.

### D2. Off by default

A forgotten setting must not publish the docs in production. `make dev` and `make local`
turn them on, where they are useful.

Alternatives considered:
- *Protect the docs behind HTTP Basic or a token*: a secret to manage and a middleware to
  maintain, for pages nobody needs in production. Rejected.
- *Serve them only on a separate port*: needs a second server process. Rejected.

## Risks

- Existing deployments lose `/docs` on upgrade: flagged as **Breaking** in the changelog.
