# request-capture Specification

## Purpose
TBD - created by archiving change add-request-capture. Update Purpose after archive.

## Requirements

### Requirement: Source declaration

The system SHALL serve a catalog of request sources declared in a configurable Python
module (`DISPYTCHR_SOURCES_MODULE`), kept outside the repository by whoever runs
dispytchr. Each source MUST declare an identifier, a kind, the list of allowed origins (for
`public` sources), the version of the consent wording it displays, its rate limit and its
actions. The only supported kind in this change is `public`. Additional allowed origins
MAY be provided per environment (e.g. a local origin in development). Email templates
SHALL be read from a configurable directory (`DISPYTCHR_TEMPLATES_DIR`). Both settings
are required: the application MUST NOT fall back to the example shipped with dispytchr.

#### Scenario: Declared source

- **WHEN** the catalog declares the source `example-signup` of kind `public` allowed from
  `https://www.example.org`
- **THEN** the endpoint `POST /sources/example-signup/requests` accepts requests

#### Scenario: Own sources module

- **WHEN** `DISPYTCHR_SOURCES_MODULE` names an importable module whose `SOURCES` declares
  the source `my-form`, and `DISPYTCHR_TEMPLATES_DIR` holds the templates of its actions
- **THEN** the endpoint `POST /sources/my-form/requests` accepts requests and the example
  sources are not served

#### Scenario: Sources or templates not configured

- **WHEN** `DISPYTCHR_SOURCES_MODULE` or `DISPYTCHR_TEMPLATES_DIR` is not set
- **THEN** the application MUST NOT start, and the error names the missing setting

#### Scenario: Unusable sources module

- **WHEN** `DISPYTCHR_SOURCES_MODULE` names a module that cannot be imported, or whose
  `SOURCES` is missing, empty, or not a tuple of sources
- **THEN** the application MUST NOT start, and the error names the module

#### Scenario: Missing templates directory

- **WHEN** `DISPYTCHR_TEMPLATES_DIR` names a directory that does not exist
- **THEN** the application MUST NOT start, and the error names the directory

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
`false`) and `website` (string, optional, honeypot). Once the request is stored, the
system SHALL run the source's actions and answer `201 Created` when none of them failed
(each one succeeded or was skipped), `503 Service Unavailable` otherwise.

#### Scenario: Valid submission

- **WHEN** a client posts `{"email": "alice@example.com", "newsletter_consent": true}`
  to `/sources/example-signup/requests` from an allowed origin and every action succeeds
- **THEN** the system responds `201 Created` with a body `{"request_id": "<id>"}`
- **AND** the request and the contact are stored as described in `contact-store`

#### Scenario: Action skipped by its cooldown

- **WHEN** a valid submission is stored and its only action is skipped because of the
  per-contact cooldown
- **THEN** the system responds `201 Created`, exactly as when the email is sent, so the
  answer does not reveal that the address is already known

#### Scenario: Action failure

- **WHEN** a valid submission is stored but one of its actions fails
- **THEN** the system responds `503 Service Unavailable` with a body
  `{"detail": "...", "request_id": "<id>"}`
- **AND** the request and the contact remain stored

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

- **WHEN** a request to `/sources/example-signup/requests` carries
  `Origin: https://www.example.org`
- **THEN** the request is processed and the response carries
  `Access-Control-Allow-Origin: https://www.example.org`

#### Scenario: Foreign origin

- **WHEN** a request carries `Origin: https://evil.example`
- **THEN** the system responds `403 Forbidden` and stores nothing

#### Scenario: Missing origin

- **WHEN** a request to a `public` source carries no `Origin` header
- **THEN** the system responds `403 Forbidden` and stores nothing

#### Scenario: Preflight

- **WHEN** a browser sends `OPTIONS /sources/example-signup/requests` from an allowed origin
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
