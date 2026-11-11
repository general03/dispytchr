# contact-store Specification

## Purpose
TBD - created by archiving change add-request-capture. Update Purpose after archive.

## Requirements

### Requirement: Email normalization

The system SHALL normalize an email address before any comparison or storage by
trimming surrounding whitespace and lowercasing it. An address MUST contain exactly one
`@`, a non-empty local part, a domain containing at least one dot, no whitespace, and
MUST NOT exceed 254 characters.

#### Scenario: Normalization

- **WHEN** a request is captured with `"  Alice@Example.COM "`
- **THEN** the stored contact email is `alice@example.com`

#### Scenario: Rejected address

- **WHEN** a request is captured with `alice@localhost`
- **THEN** the capture is rejected as an invalid email

### Requirement: One contact per email

The system SHALL keep exactly one contact per normalized email. Capturing a request for
an email that already belongs to a contact MUST reuse that contact.

#### Scenario: First request

- **WHEN** a request is captured for `alice@example.com` and no contact exists for it
- **THEN** a contact is created with this email and its first-seen timestamp

#### Scenario: Returning contact

- **WHEN** a second request is captured for `ALICE@example.com`
- **THEN** no new contact is created
- **AND** the new request is linked to the existing contact

#### Scenario: Concurrent first requests

- **WHEN** two requests for the same new email are captured at the same time (e.g. a
  double click)
- **THEN** both succeed and exactly one contact exists, linked to both requests

### Requirement: Request history

The system SHALL store every captured request as an immutable record holding its
identifier, the source identifier, the reception timestamp, the contact it belongs to
and the submitted payload (excluding the honeypot field).

#### Scenario: History of a contact

- **WHEN** three requests are captured for the same email
- **THEN** the contact has three requests, ordered by reception timestamp

#### Scenario: Atomic capture

- **WHEN** storing the request fails after the contact was created or updated
- **THEN** neither the contact change nor the request is persisted

### Requirement: Newsletter consent

The system SHALL record a newsletter consent on the contact when a request is captured
with `newsletter_consent: true`. The consent MUST record its purpose (`newsletter`),
the timestamp, the source, the request that carried it and the consent wording version
declared by the source.

#### Scenario: Consent given

- **WHEN** a request is captured with `newsletter_consent: true` from `example-signup`
- **THEN** the contact has an active `newsletter` consent referencing this request and
  the wording version of `example-signup`

#### Scenario: No consent

- **WHEN** a request is captured with `newsletter_consent: false` from a new contact
- **THEN** the contact has no `newsletter` consent

#### Scenario: Unchecked box does not withdraw consent

- **WHEN** a contact with an active `newsletter` consent submits a new request with
  `newsletter_consent: false`
- **THEN** the existing consent stays active

#### Scenario: Consent renewed

- **WHEN** a contact with an active `newsletter` consent submits a new request with
  `newsletter_consent: true`
- **THEN** the existing consent is kept and the new request is also recorded as proof
