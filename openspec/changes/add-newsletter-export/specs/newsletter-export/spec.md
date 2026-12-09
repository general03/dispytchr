## Purpose

Lets the operator bring the contacts who gave their newsletter consent into a newsletter
platform that only accepts an imported list, even when dispytchr runs where nobody can
open a shell.

## ADDED Requirements

### Requirement: Newsletter export lists consenting contacts

The system SHALL provide a command that produces a CSV file with the header
`email,source`, then one line per contact with an active newsletter consent: its
normalized address and the id of the source that first granted that consent. Other
contacts MUST NOT appear. Each address MUST appear once, and the lines SHALL be ordered
by the time the consent was first granted. By default the command writes the file to standard output.
The command MUST NOT change any stored data.

#### Scenario: Consenting and non-consenting contacts

- **WHEN** `alice@example.com` gave newsletter consent and `bob@example.com` sent a
  request without it
- **THEN** the export holds the header `email,source` and the line
  `alice@example.com,example-signup` only

#### Scenario: Consent renewed

- **WHEN** `alice@example.com` gave newsletter consent in two requests
- **THEN** the export lists `alice@example.com` once

#### Scenario: Consent renewed from another source

- **WHEN** `alice@example.com` gave newsletter consent through `example-signup`, then
  again through `example-backend`
- **THEN** the export lists `alice@example.com,example-signup`, the source that first
  granted the consent

#### Scenario: Nobody consented

- **WHEN** no contact has an active newsletter consent
- **THEN** the export holds the header `email,source` only and the command succeeds

#### Scenario: Nothing changes

- **WHEN** the export runs
- **THEN** no contact, consent, request or action is created, changed or deleted

### Requirement: No formula in the export

The export MUST leave out any address that starts with `=`, `+` or `-`, because a
spreadsheet that opens the file would read that cell as a formula. The count of contacts
SHALL not include them.

#### Scenario: Address read as a formula

- **WHEN** `=cmd@example.com` and `alice@example.com` gave newsletter consent
- **THEN** the export lists `alice@example.com` only, and counts 1 contact

#### Scenario: Character elsewhere in the address

- **WHEN** `alice+news@example.com` gave newsletter consent
- **THEN** the export lists `alice+news@example.com`

### Requirement: Export period

The command SHALL accept either `--since YYYY-MM-DD`, which keeps the contacts whose
newsletter consent was granted or renewed on or after the start of that day in UTC, or
`--last-days N` (N at least 1), which keeps those granted or renewed in the N days before
the run. Without either, every consenting contact is listed. Both together, a value that
is not a valid date, or an N below 1 MUST stop the command with an error naming the
option, before any data is read.

#### Scenario: Since a day

- **WHEN** `alice@example.com` consented on 2026-11-20 and `carol@example.com` on
  2026-12-01
- **AND** the export runs with `--since 2026-12-01`
- **THEN** it lists `carol@example.com` only

#### Scenario: Last days

- **WHEN** the export runs on 2026-12-08 at 08:00 UTC with `--last-days 7`
- **AND** `alice@example.com` consented on 2026-11-30 and `carol@example.com` on
  2026-12-02
- **THEN** it lists `carol@example.com` only

#### Scenario: Renewal counts

- **WHEN** `alice@example.com` consented on 2026-11-20 and again on 2026-12-02
- **AND** the export runs with `--since 2026-12-01`
- **THEN** it lists `alice@example.com`

#### Scenario: Invalid period

- **WHEN** the export runs with `--since 01/12/2026`, with `--last-days 0`, or with both
  `--since` and `--last-days`
- **THEN** it stops with an error naming the option and produces no file

### Requirement: Export sent by email

With `--send-to ADDRESS`, the command SHALL email the CSV file as an attachment to that
address through the configured SMTP server, instead of writing it to standard output, with
the number of contacts and the period in the subject. The email MUST be sent even when
nobody is listed. An invalid address or an email refused by the SMTP server MUST end the
command with a non-zero status.

#### Scenario: Export sent

- **WHEN** the export runs with `--last-days 7 --send-to owner@example.org` and two
  contacts are listed
- **THEN** `owner@example.org` receives one email whose subject gives 2 contacts and the
  period, with a CSV attachment holding the header and the lines of the two contacts
- **AND** standard output holds no address

#### Scenario: Empty export sent

- **WHEN** the export runs with `--send-to owner@example.org` and nobody is listed
- **THEN** `owner@example.org` receives an email giving 0 contacts, with a CSV attachment
  holding the header only

#### Scenario: Invalid recipient

- **WHEN** the export runs with `--send-to owner`
- **THEN** it stops with an error naming `--send-to` and reads no data

#### Scenario: SMTP server unavailable

- **WHEN** the SMTP server refuses the connection
- **THEN** the command exits with a non-zero status and an error summary such as
  `smtp connection error`

### Requirement: No address outside the export

The command SHALL log the number of exported contacts. Its logs and its error messages
MUST NOT contain an email address, neither a listed contact's nor the recipient's.

#### Scenario: Export logged

- **WHEN** the export lists two contacts
- **THEN** a log record on standard error holds the count `2` and no address

#### Scenario: Database unavailable

- **WHEN** the database cannot be reached
- **THEN** the command fails with a non-zero exit status, produces no file and sends no
  email
