## MODIFIED Requirements

### Requirement: Request traces

The system SHALL record one trace per HTTP request to a source, named after the route
template, with its status code. The trace MUST contain a span for each SQL statement. The
worker SHALL record a span for each SQL statement, each action run and each email send.
Requests to `/health` MUST NOT be traced.

#### Scenario: Successful submission

- **WHEN** a submission to `example-signup` is answered `201`, then the worker sends the
  welcome email
- **THEN** the request trace holds a request span for `POST /sources/{source_id}/requests`
  with status `201` and child spans for the SQL statements
- **AND** the worker records spans for the action `send-welcome` and for the email send

#### Scenario: Failed action

- **WHEN** the SMTP server refuses the connection while the worker tries an action
- **THEN** the action span and the email send span are marked as errors with the summary
  `smtp connection refused`

#### Scenario: Skipped action

- **WHEN** an action is skipped because of its cooldown
- **THEN** no action span and no email send span are recorded for it

#### Scenario: Health check

- **WHEN** `GET /health` is called
- **THEN** no trace is recorded

### Requirement: Operation metrics

The system SHALL count captured requests per source, and finished action attempts per
source, action and outcome (`succeeded`, `failed`, `skipped`). It SHALL measure the
duration of each action run and of each HTTP request per route, method and status code.

#### Scenario: Capture counted

- **WHEN** a submission to `example-signup` is stored
- **THEN** the captured requests count for source `example-signup` grows by one

#### Scenario: Attempt outcomes counted

- **WHEN** the action `send-welcome` succeeds, then is skipped for the same contact, then
  fails on its last try for another contact
- **THEN** the attempt count of `send-welcome` grows by one for each of `succeeded`,
  `skipped` and `failed`
- **AND** a failed try that will be retried does not change the attempt count

#### Scenario: Rejected submissions measured

- **WHEN** a submission is answered `429`
- **THEN** the HTTP request duration is recorded for its route with that status code

#### Scenario: Honeypot not counted as a capture

- **WHEN** a submission fills the honeypot
- **THEN** the captured requests count does not change

### Requirement: Operation logs

The system SHALL write one log record at start-up, per stored request, per finished action
attempt, per failed try, per email accepted by the SMTP server and per unhandled error.
Each record MUST carry the request id, source and action it concerns, and the trace it
belongs to. Logs MUST always go to standard error, and to the backend when export is on.

#### Scenario: Start-up logged

- **WHEN** the application starts
- **THEN** an info record holds the source ids, the SMTP server, its security mode and
  whether telemetry is exported
- **AND** it holds neither the sender address, nor the SMTP username, nor the password

#### Scenario: Email acceptance logged

- **WHEN** the SMTP server accepts an email
- **THEN** an info record holds the SMTP server, without the recipient address

#### Scenario: Capture logged

- **WHEN** a submission is stored
- **THEN** an info record holds its request id and source id

#### Scenario: Action failure logged

- **WHEN** a try of an action fails
- **THEN** a warning record holds the request id, the action name, the try number, the
  error summary and the next try time, or the attempt record says `failed` after the last
  try

#### Scenario: Unhandled error logged

- **WHEN** an unexpected error answers a submission with `500`
- **THEN** an error record holds the exception type and the stack frames
- **AND** the trace id of the request

#### Scenario: Logs without export

- **WHEN** export is off and a submission is stored
- **THEN** the capture record is still written to standard error
