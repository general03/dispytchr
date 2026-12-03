# Spec Delta

## Purpose

Tells the team, in their chat channel, that a request was captured, so they see activity
as it happens without reading the database. The message carries no personal data.

## ADDED Requirements

### Requirement: Team notification per captured request

A `notification` action SHALL post one message to the team's chat channel for each
request captured from a source that declares it. It has no cooldown: every captured
request is notified, a resubmission by the same contact included. Like any action, it is
queued with the request, run by the worker after the submission is answered, and
recorded as an attempt.

#### Scenario: Request captured from a source with a notification action

- **WHEN** a request is captured from `example-signup`, which declares a notification
  action
- **AND** the worker runs the queued action
- **THEN** one message is posted to the team's channel
- **AND** a `succeeded` attempt is recorded for the request

#### Scenario: Resubmission

- **WHEN** the same contact submits the form twice within a minute
- **THEN** two messages are posted, one per request
- **AND** no attempt is recorded as `skipped`

#### Scenario: Source without a notification action

- **WHEN** a request is captured from a source that declares only an email action
- **THEN** no message is posted to the team's channel

### Requirement: Notification content

The message SHALL name the source of the request and say whether this request gave a
newsletter consent, as `New request on <source id> (newsletter: yes)` or `New request
on <source id> (newsletter: no)`. The message MUST NOT contain the contact's email
address, nor any other field of the submitted payload.

#### Scenario: Request with newsletter consent

- **WHEN** a request is captured from `example-signup` with `newsletter_consent: true`
- **THEN** the message is `New request on example-signup (newsletter: yes)`

#### Scenario: Request without newsletter consent

- **WHEN** a request is captured from `example-signup` with `newsletter_consent: false`
  from a contact who gave a newsletter consent through an earlier request
- **THEN** the message is `New request on example-signup (newsletter: no)`

#### Scenario: No personal data

- **WHEN** a request is captured for `alice@example.com`
- **THEN** the posted message does not contain `alice@example.com` nor any part of it

### Requirement: Notification failures

A message that the chat service does not accept (no answer within the timeout of 10
seconds, connection error, or an answer other than success) SHALL count as a failed try
of the action, retried as described for every action. The error summary MUST say what
failed (`notification timeout`, `notification refused: http 404`, ...) and MUST NOT
contain the destination URL, which is a secret. Logs and stored attempts MUST NOT
contain it either.

#### Scenario: Chat service unreachable

- **WHEN** the chat service refuses the connection on the first try
- **THEN** the try fails with a summary that does not contain the destination URL
- **AND** the action is tried again after the retry delay

#### Scenario: Destination revoked

- **WHEN** the chat service answers `404` on every allowed try
- **THEN** a `failed` attempt is recorded with the summary `notification refused: http
  404`

#### Scenario: Slow chat service

- **WHEN** the chat service does not answer within 10 seconds
- **THEN** the try fails with the summary `notification timeout`

### Requirement: Notification destination setting

The destination of the messages SHALL be set by the operator outside the sources, as a
secret setting (`DISPYTCHR_SLACK_WEBHOOK_URL`). It MUST be an `https` URL. The
application MUST NOT start when the setting is invalid, nor when a source declares a
notification action and the setting is missing. Without any notification action, the
setting MAY stay unset.

#### Scenario: Missing destination

- **WHEN** a source declares a notification action and `DISPYTCHR_SLACK_WEBHOOK_URL` is
  not set
- **THEN** building the application fails and names the source, the action and the
  missing setting

#### Scenario: Plain HTTP destination

- **WHEN** `DISPYTCHR_SLACK_WEBHOOK_URL` starts with `http://`
- **THEN** building the application fails and says the URL must use `https`, without
  repeating the URL

#### Scenario: No notification action

- **WHEN** no source declares a notification action and the setting is not set
- **THEN** the application starts
