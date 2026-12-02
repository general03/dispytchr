# api-documentation Specification

## Purpose

Lets whoever runs dispytchr read its API documentation in development without publishing
it in production.

## Requirements

### Requirement: API documentation is opt-in

The system SHALL serve the OpenAPI schema (`/openapi.json`), Swagger UI (`/docs`) and ReDoc
(`/redoc`) only when `DISPYTCHR_API_DOCS` is `true`. The setting MUST default to `false`,
and any value other than `true` or `false` (any case, surrounding spaces ignored) MUST
stop the application at start-up with an error naming the variable.

#### Scenario: Docs off by default

- **WHEN** dispytchr starts without `DISPYTCHR_API_DOCS`
- **AND** a client requests `/openapi.json`, `/docs` or `/redoc`
- **THEN** the response is `404`

#### Scenario: Docs turned on

- **WHEN** dispytchr starts with `DISPYTCHR_API_DOCS=true`
- **AND** a client requests `/openapi.json`, `/docs` or `/redoc`
- **THEN** the response is `200`
- **AND** the schema lists every route, with each status it can answer

#### Scenario: Invalid value

- **WHEN** dispytchr starts with `DISPYTCHR_API_DOCS=yes`
- **THEN** it stops with an error naming `DISPYTCHR_API_DOCS`
