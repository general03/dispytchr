# ADR 0002 — FastAPI as the HTTP inbound adapter

- **Status:** accepted
- **Date:** 2026-11-09

## Context

Customer requests arrive over HTTP (browser forms first, webhooks later). The HTTP layer
needs request validation, a documented contract that callers (web pages with a form) can rely
on, CORS, and a test client. It must stay an adapter: business rules may not depend on
it (ADR 0001).

## Decision

Use [FastAPI](https://fastapi.tiangolo.com/) as the HTTP inbound adapter, confined to
`adapters/inbound/http`:

- `create_app(use_cases)` is a factory receiving the use cases built by `bootstrap.py`;
  no global state, and tests inject fakes.
- Routers are thin: validate the input with a Pydantic schema, map it to an inbound port input, call
  the use case, map the result to a response schema.
- Pydantic models are HTTP DTOs, named `XRequest` (input) and `XResponse` (output), and
  declared on each route for every status code it can answer, so the OpenAPI document is
  the complete contract. The domain keeps its own dataclasses.
- Domain errors are mapped to HTTP status codes in `errors.py`.
- Use cases are synchronous; endpoints are `def` functions run in FastAPI's threadpool.

## Consequences

- OpenAPI documentation (`/docs`, `/redoc`, `/openapi.json`) is generated from the code.
- Pydantic and FastAPI never leak into `domain` or `application`.
- Async is kept out of the core; to revisit only if throughput requires it.
- Replacing FastAPI would only affect `adapters/inbound/http` and `asgi.py`.
