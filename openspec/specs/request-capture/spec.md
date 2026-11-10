# request-capture Specification

## Purpose
TBD - created by archiving change add-request-capture. Update Purpose after archive.

## Requirements

### Requirement: Source declaration

The system SHALL serve a catalog of request sources declared with the application.
Each source MUST declare an identifier, a kind, the list of allowed origins (for
`public` sources), the version of the consent wording it displays and its rate limit.
The only supported kind in this change is `public`. Additional allowed origins MAY be
provided per environment (e.g. a local origin in development).

#### Scenario: Declared source

- **WHEN** the catalog declares the source `solid-ebook` of kind `public` allowed from
  `https://les-principes-solid-en-python.fr`
- **THEN** the endpoint `POST /sources/solid-ebook/requests` accepts requests

#### Scenario: Invalid source identifier

- **WHEN** a source is declared with an identifier that is not lowercase letters,
  digits and hyphens
- **THEN** building the catalog MUST fail and name the offending identifier, so the
  application cannot start

#### Scenario: Duplicate source identifier

- **WHEN** two sources share the same identifier
- **THEN** building the catalog MUST fail, so the application cannot start

#### Scenario: Extra origin per environment

- **WHEN** the environment adds `http://localhost:8080` as an allowed origin
- **THEN** requests from that origin are accepted in addition to the declared ones

### Requirement: Request submission contract

The system SHALL expose `POST /sources/{source_id}/requests` accepting a JSON body with
`email` (string, required), `newsletter_consent` (boolean, optional, defaults to
`false`) and `website` (string, optional, honeypot).

#### Scenario: Valid submission

- **WHEN** a client posts `{"email": "alice@example.com", "newsletter_consent": true}`
  to `/sources/solid-ebook/requests` from an allowed origin
- **THEN** the system responds `201 Created` with a body `{"request_id": "<id>"}`
- **AND** the request and the contact are stored as described in `contact-store`

#### Scenario: Unknown source

- **WHEN** a client posts to `/sources/unknown/requests`
- **THEN** the system responds `404 Not Found` and stores nothing

#### Scenario: Invalid email

- **WHEN** a client posts `{"email": "not-an-email"}`
- **THEN** the system responds `422 Unprocessable Entity` and stores nothing

#### Scenario: Missing email

- **WHEN** a client posts `{}`
- **THEN** the system responds `422 Unprocessable Entity` and stores nothing

#### Scenario: Oversized body

- **WHEN** a client posts a body larger than 4 KiB
- **THEN** the system responds `413 Content Too Large` and stores nothing

### Requirement: Origin restriction for public sources

For a `public` source, the system MUST only accept requests whose `Origin` header is
in the source's allowed origins, and SHALL answer CORS preflight requests only for
those origins.

#### Scenario: Allowed origin

- **WHEN** a request to `/sources/solid-ebook/requests` carries
  `Origin: https://les-principes-solid-en-python.fr`
- **THEN** the request is processed and the response carries
  `Access-Control-Allow-Origin: https://les-principes-solid-en-python.fr`

#### Scenario: Foreign origin

- **WHEN** a request carries `Origin: https://evil.example`
- **THEN** the system responds `403 Forbidden` and stores nothing

#### Scenario: Missing origin

- **WHEN** a request to a `public` source carries no `Origin` header
- **THEN** the system responds `403 Forbidden` and stores nothing

#### Scenario: Preflight

- **WHEN** a browser sends `OPTIONS /sources/solid-ebook/requests` from an allowed origin
- **THEN** the system answers the preflight allowing method `POST` and header
  `Content-Type`

### Requirement: Rate limiting of public sources

The system MUST limit the number of submissions per client IP address and per source
over a sliding window. The default limit is 5 submissions per IP per 10 minutes and is
configurable per source.

#### Scenario: Under the limit

- **WHEN** a client sends its 5th submission within 10 minutes
- **THEN** the submission is processed normally

#### Scenario: Over the limit

- **WHEN** the same client sends a 6th submission within 10 minutes
- **THEN** the system responds `429 Too Many Requests` with a `Retry-After` header
- **AND** stores nothing

#### Scenario: IP is not persisted

- **WHEN** any submission is stored
- **THEN** the client IP address MUST NOT appear in the stored data

### Requirement: Honeypot

The system SHALL treat a submission whose `website` field is non-empty as spam: it
MUST respond as if the submission succeeded and MUST NOT store anything.

#### Scenario: Bot fills the honeypot

- **WHEN** a client posts `{"email": "bot@example.com", "website": "http://spam"}`
- **THEN** the system responds `201 Created` with a `request_id`
- **AND** no contact, request or consent is stored
