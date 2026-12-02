## MODIFIED Requirements

### Requirement: Request submission contract

The system SHALL expose `POST /sources/{source_id}/requests` accepting a JSON body with
`email` (string, required), `newsletter_consent` (boolean, optional, defaults to
`false`) and `website` (string, optional, honeypot). Once the request and its actions are
stored, the system SHALL answer `201 Created`. The answer MUST NOT depend on the outcome
of the actions, which run later.

#### Scenario: Valid submission

- **WHEN** a client posts `{"email": "alice@example.com", "newsletter_consent": true}`
  to `/sources/example-signup/requests` from an allowed origin
- **THEN** the system responds `201 Created` with a body `{"request_id": "<id>"}`
- **AND** the request and the contact are stored as described in `contact-store`
- **AND** the actions of the source are queued

#### Scenario: Action failure

- **WHEN** a valid submission is stored while the SMTP server is unreachable
- **THEN** the system responds `201 Created`
- **AND** the email action is retried later as described in `action-dispatch`

#### Scenario: Action skipped by its cooldown

- **WHEN** a valid submission is stored for a contact who received the email a few
  minutes ago
- **THEN** the system responds `201 Created`, exactly as for a new contact, so the answer
  does not reveal that the address is already known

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
