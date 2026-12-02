# action-dispatch Specification

## Purpose
TBD - created by archiving change add-action-dispatch. Update Purpose after archive.

## Requirements

### Requirement: Dispatch policy per source

Each source SHALL declare, with its other settings in the source catalog, the ordered
list of actions to run after a request is captured. A source MAY declare no action. The
application MUST NOT start when an action references an unknown template or misses a
parameter its template requires.

#### Scenario: Source with an email action

- **WHEN** the source `example-signup` declares one action of type `email` with template
  `welcome` and an `link_url`
- **THEN** every request captured from `example-signup` triggers that email action

#### Scenario: Source without action

- **WHEN** a source declares no action
- **THEN** captured requests trigger nothing and the submission answers `201`

#### Scenario: Action name shared by two sources

- **WHEN** two sources declare an action with the same name
- **THEN** building the application MUST fail and name the action, because the cooldown
  looks up past attempts by action name

#### Scenario: Misconfigured action

- **WHEN** an `email` action references a template that does not exist, or the
  `welcome` template is used without the `link_url` parameter
- **THEN** building the application MUST fail and name the source and the action

### Requirement: Actions run after the capture is committed

The system SHALL run the actions of a request only after the contact, the request and
the consent are durably stored, in the order declared by the source. A failing action
MUST NOT prevent the following actions from being attempted, and MUST NOT roll back the
capture.

#### Scenario: Storage fails

- **WHEN** storing the capture fails
- **THEN** no action is attempted

#### Scenario: An action fails

- **WHEN** the first of two actions fails
- **THEN** the second action is still attempted
- **AND** the contact and the request remain stored

### Requirement: Action attempts are recorded

The system SHALL record every action attempt with the request id, the action name, the
attempt timestamp, its outcome (`succeeded`, `failed` or `skipped`) and, on failure, an
error summary. Attempts MUST NOT store the email body nor the recipient address.

#### Scenario: Successful attempt

- **WHEN** the welcome email is accepted by the SMTP server
- **THEN** an attempt `succeeded` is recorded for the request

#### Scenario: Failed attempt

- **WHEN** the SMTP server is unreachable
- **THEN** an attempt `failed` is recorded with an error summary such as
  `smtp connection refused`

#### Scenario: Resubmission

- **WHEN** a visitor resubmits the form after a failure
- **THEN** a new request is captured for the same contact and the actions are attempted
  again for that new request

### Requirement: Email content

An `email` action SHALL send to the contact's email, from the configured sender address,
a message with a subject, a plain-text part and an HTML part, rendered from the action's
template with its parameters. The message MUST NOT carry any attachment and MUST be
sent whether or not the contact has a newsletter consent.

#### Scenario: Visitor without newsletter consent

- **WHEN** a request is captured from `example-signup` with `newsletter_consent: false`
- **THEN** the welcome email is sent to the contact

#### Scenario: Content

- **WHEN** the welcome email of `example-signup` is sent with the parameter `link_url`
- **THEN** both parts contain the configured `link_url`
- **AND** the message has no attachment

#### Scenario: Returning contact

- **WHEN** a contact whose last successful welcome email is older than the cooldown
  submits the form again
- **THEN** the welcome email is sent again

### Requirement: Send cooldown per contact

Each `email` action SHALL declare a cooldown (1 hour for `send-welcome`). When the contact
of a request already has a `succeeded` attempt of the same action within the cooldown,
the system MUST NOT run the action again and SHALL record the attempt as `skipped`.
Failed and skipped attempts MUST NOT start a cooldown.

#### Scenario: Second submission within the cooldown

- **WHEN** the welcome email was sent successfully to `alice@example.com` 10 minutes ago
- **AND** a new request is captured for `alice@example.com`
- **THEN** no email is sent
- **AND** a `skipped` attempt is recorded for the new request

#### Scenario: Submission after the cooldown

- **WHEN** the last successful welcome email to `alice@example.com` was sent 2 hours ago
- **AND** a new request is captured for `alice@example.com`
- **THEN** the welcome email is sent

#### Scenario: Retry after a failure

- **WHEN** the last welcome email attempt for `alice@example.com` failed 1 minute ago
- **AND** a new request is captured for `alice@example.com`
- **THEN** the welcome email is sent

### Requirement: Bounded email sending time

The system MUST abort an SMTP exchange that takes longer than a configurable timeout
(default 10 seconds) and record it as a failed attempt.

#### Scenario: Slow SMTP server

- **WHEN** the SMTP server does not answer within the timeout
- **THEN** the attempt is recorded as `failed` with the summary `smtp timeout`
