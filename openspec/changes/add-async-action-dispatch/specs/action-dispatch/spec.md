## MODIFIED Requirements

### Requirement: Actions run after the capture is committed

The system SHALL queue the actions of a request in the same transaction that stores the
contact, the request and the consent, so that a request is never stored without its
actions and no action exists without its request. A separate worker SHALL run the queued
actions in the background, never during the HTTP request. The first try of each action
of a request SHALL follow the order declared by the source. A failing action MUST NOT
prevent the following actions from being tried, and MUST NOT roll back the capture.

#### Scenario: Storage fails

- **WHEN** storing the capture fails
- **THEN** no action is queued and none is run

#### Scenario: Actions are queued, not run, during the submission

- **WHEN** a request is captured from a source with one email action
- **THEN** the action is queued with the request
- **AND** no email is sent before the submission is answered

#### Scenario: The worker runs a queued action

- **WHEN** the worker runs while an action is queued and due
- **THEN** the action is run and its attempt is recorded

#### Scenario: An action fails

- **WHEN** the first of two actions of a request fails
- **THEN** the second action is still tried
- **AND** the contact and the request remain stored

#### Scenario: No worker running

- **WHEN** requests are captured while no worker runs
- **THEN** their actions stay queued, and run once a worker starts

### Requirement: Action attempts are recorded

The system SHALL record one attempt per action of a request once that action is
finished, with the request id, the action name, the time of its last try, its outcome
(`succeeded`, `failed` or `skipped`) and, on failure, an error summary. An action is
finished when it succeeds, is skipped, or fails on its last allowed try. Attempts and
queued actions MUST NOT store the email body nor the recipient address.

#### Scenario: Successful attempt

- **WHEN** the welcome email is accepted by the SMTP server
- **THEN** an attempt `succeeded` is recorded for the request

#### Scenario: Failed attempt

- **WHEN** the SMTP server is unreachable on every allowed try
- **THEN** an attempt `failed` is recorded with the summary of the last error, such as
  `smtp connection refused`

#### Scenario: Succeeds on a retry

- **WHEN** the first try of the welcome email fails and the second one succeeds
- **THEN** one attempt `succeeded` is recorded for the request

#### Scenario: Resubmission

- **WHEN** a visitor submits the form again
- **THEN** a new request is captured for the same contact and its actions are queued
  for that new request

### Requirement: Bounded email sending time

The system MUST abort an SMTP exchange that takes longer than a configurable timeout
(default 10 seconds) and count it as a failed try.

#### Scenario: Slow SMTP server

- **WHEN** the SMTP server does not answer within the timeout
- **THEN** the try fails with the summary `smtp timeout` and the action is retried later

## ADDED Requirements

### Requirement: Failed tries are retried

The system SHALL retry an action whose try failed, after a delay that grows with each
try (1 minute after the first failure, then doubling, at most 1 hour), up to 5 tries in
total. After the last failed try, the action is finished as `failed` and MUST NOT be
tried again. Each failed try SHALL be logged with the request id, the action name, the
try number and the error summary.

#### Scenario: Retry after a delay

- **WHEN** the first try of an action fails
- **THEN** the action is not tried again before 1 minute
- **AND** it is tried again once the delay is over

#### Scenario: Last try fails

- **WHEN** the 5th try of an action fails
- **THEN** a `failed` attempt is recorded and the action is no longer queued

#### Scenario: Cooldown checked on each try

- **WHEN** an action is retried and, in between, the same action succeeded for the same
  contact through another request
- **THEN** the retry is not run and the action is finished as `skipped`

### Requirement: Worker process

The system SHALL provide a worker command that runs queued actions. By default it runs
until it is stopped, checking for due actions every few seconds. With the `--once`
option it MUST run every action due at start, then exit, so it can run from a scheduler.
On a stop signal it MUST finish the action in progress before exiting. Several workers
MAY run at the same time: an action MUST NOT be tried by two workers at once.

#### Scenario: Run once

- **WHEN** `dispytchr-worker --once` starts with three due actions
- **THEN** it runs the three actions and exits with status 0

#### Scenario: Stop signal during an action

- **WHEN** the worker receives a stop signal while it sends an email
- **THEN** it finishes that try, records its outcome, and exits

#### Scenario: Two workers

- **WHEN** two workers run at the same time and one action is due
- **THEN** exactly one of them tries the action

#### Scenario: Worker stops during a try

- **WHEN** a worker process dies while an action is being tried
- **THEN** the action becomes due again after a lock delay and another try runs it
