## MODIFIED Requirements

### Requirement: Request submission contract

The system SHALL expose `POST /sources/{source_id}/requests` accepting a JSON body with
`email` (string, required), `newsletter_consent` (boolean, optional, defaults to
`false`) and `website` (string, optional, honeypot). Once the request is stored, the
system SHALL run the source's actions and answer `201 Created` when none of them failed
(each one succeeded or was skipped), `503 Service Unavailable` otherwise.

#### Scenario: Valid submission

- **WHEN** a client posts `{"email": "alice@example.com", "newsletter_consent": true}`
  to `/sources/solid-ebook/requests` from an allowed origin and every action succeeds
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
