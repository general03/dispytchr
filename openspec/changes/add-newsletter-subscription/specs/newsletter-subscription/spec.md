## ADDED Requirements

### Requirement: Newsletter subscription action

A source SHALL be able to declare, among its actions, a newsletter subscription action
with a name, the newsletter publication to subscribe to, and a cooldown. The application
MUST NOT start when the publication is missing or is not a valid host name.

#### Scenario: Declared action

- **WHEN** the source `example-signup` declares a newsletter subscription action
  `join-newsletter` for the publication `example.substack.com`
- **THEN** consenting contacts captured from `example-signup` are subscribed to
  `example.substack.com`

#### Scenario: Invalid publication

- **WHEN** a newsletter subscription action is declared with an empty publication, or
  with `https://example.substack.com/` instead of a host name
- **THEN** building the application MUST fail and name the source and the action

### Requirement: Only consenting contacts are subscribed

The system MUST queue a newsletter subscription action for a request only when, once the
request is stored, its contact has an active newsletter consent. A request without
consent from a contact who never consented MUST NOT queue the action and MUST NOT send
the address to the newsletter platform. A request without consent MUST NOT withdraw an
earlier consent.

#### Scenario: Box ticked

- **WHEN** a request with `newsletter_consent: true` is captured from a source with a
  newsletter subscription action
- **THEN** the action is queued and the contact is subscribed

#### Scenario: Box not ticked, never consented

- **WHEN** a request with `newsletter_consent: false` is captured for a contact without
  newsletter consent
- **THEN** the newsletter subscription action is not queued and no attempt is recorded
  for it
- **AND** the other actions of the source, such as an email, are queued as usual

#### Scenario: Box not ticked, consented before

- **WHEN** a request with `newsletter_consent: false` is captured for a contact who gave
  newsletter consent in an earlier request
- **THEN** the newsletter subscription action is queued, subject to its cooldown

### Requirement: Subscription outcome

The system SHALL consider a subscription successful when the newsletter platform accepts
it, including when the address is already subscribed. Any other answer, a network error,
or no answer within 10 seconds MUST count as a failed try, retried as described in
`action-dispatch`. The error summary MUST NOT contain the address and SHALL name the
cause (for example `newsletter http 429` or `newsletter timeout`).

#### Scenario: Accepted

- **WHEN** the platform accepts the subscription of `alice@example.com`
- **THEN** a `succeeded` attempt is recorded for the action

#### Scenario: Already subscribed

- **WHEN** the platform answers that `alice@example.com` is already subscribed
- **THEN** a `succeeded` attempt is recorded for the action

#### Scenario: Rate limited

- **WHEN** the platform answers `429 Too Many Requests`
- **THEN** the try fails with the summary `newsletter http 429` and is retried later

#### Scenario: Platform unreachable

- **WHEN** the platform does not answer within 10 seconds
- **THEN** the try fails with the summary `newsletter timeout` and is retried later
