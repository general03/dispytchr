## Context

Consent lives on the `Contact` aggregate: `active_consent(ConsentPurpose.NEWSLETTER)`
returns a `Consent` whose proofs (oldest first) each hold `granted_at`. In PostgreSQL, one
`consents` row per proof. `ContactRepository` reads one contact at a time. The worker added
a second process next to the API: an inbound adapter (`adapters/inbound/worker/`) that
parses its options before calling `bootstrap()`, and an entry point (`worker.py`) declared
as a script. Emails go through the `EmailSender` port (`OutgoingEmail`: to, subject, text
and HTML bodies), implemented by `SmtpEmailSender` and wrapped by `InstrumentedEmailSender`.

dispytchr may run in a serverless container with a private database (the first operator
runs it on Scaleway Serverless Containers): no shell, no direct database access. A
scheduled job running the same image on the same network can run a command. See
proposal.md for why Substack needs a CSV.

## Goals / Non-Goals

**Goals:**

- One read-only query that returns the consenting contacts, filtered in the database.
- The file reaches the operator by email from a scheduled job, or on standard output
  locally; logs never hold an address.
- Same shape as the worker: an inbound CLI adapter, use cases behind inbound ports, an
  entry point wired by `bootstrap`.

**Non-Goals:**

- Remembering what was already exported (the period comes from the command line).
- Deploying the scheduled job (it lives with the operator's infrastructure).

## Decisions

### D1. Export a file for the platform's import, not an automated push

The operator imports the CSV in Substack by hand.

Why not subscribe contacts automatically: Substack has no documented API to add a
subscriber, only the endpoint its public form posts to (`POST /api/v1/free` on the
publication). A spike on 2026-12-02 (dropped change `add-newsletter-subscription`) called
it from a local machine: `403` with Substack's generic error page in about 0.1 s, for a
new address and for a repeat, with only `{"email"}` and with every field of the form. The
answer came from Cloudflare (`server: cloudflare`, `__cf_bm` bot management cookie), which
rejects non-browser clients before Substack handles the request.

Alternatives:

- **Call the subscribe endpoint posing as a browser**: rejected, it works around a bot
  block.
- **Move the newsletter to a platform with an API**: possible later as a new action type
  next to the email action; it is the operator's choice.

### D2. Deliver by email, from a command a scheduler can run

`--send-to ADDRESS` emails the file through the SMTP server dispytchr already uses. A
scheduled job (for example weekly, `--last-days 7`) needs no shell and no database access
from outside. Alternatives:

- **An HTTP endpoint with an operator token**: rejected, it opens on a public service a
  door to every consenting address, one leaked token away.
- **A tunnel to the database** (bastion) and a local run: rejected for this repository; it
  is infrastructure, and opens access to the production database.
- **Writing the CSV to the job's output**: rejected, it would put the addresses in the
  platform's logs.
- **Object storage**: a new dependency and credentials for one file a week. Out of scope.

### D3. Outbound query `ContactRepository.with_active_consent(purpose, since)`

`with_active_consent(purpose: ConsentPurpose, since: Timestamp | None) -> Sequence[Contact]`
returns the contacts with an active consent for `purpose` and at least one proof granted
at or after `since` (all of them when `since` is `None`), ordered by their first proof.
In SQL: `contacts` joined with `consents` on `purpose`, grouped by contact, `HAVING
MAX(granted_at) >= since`, ordered by `MIN(granted_at)`; each contact is rebuilt with its
consents, like `get`.

Alternatives: load every contact and filter in Python (reads the whole table for a few new
consents); a port returning bare emails (ties the repository to one use case). Rejected.

### D4. Period, file and one use case

- `ExportPeriod` (application dataclass): `since_day: date | None` or `last_days: int |
  None`, never both, `last_days >= 1`. `start(now) -> Timestamp | None` gives the start of
  `since_day` in UTC, or `now - last_days`. It also describes itself for the subject
  (`since 2026-12-01`, `last day`, `last 7 days`, `all consents`).
- `NewsletterExportFile` (application service, stdlib `csv`): `build(contacts, day) ->
  ExportFile(filename, content, count)`, with the header `email,source` and the filename
  `newsletter-export-YYYY-MM-DD.csv`. The email column comes first, as list imports
  expect. The source is `Consent.granted_from`, the source of the first proof, like
  `Consent.granted_at` is its time: one value per contact, and the order of the file
  already follows the first proof. A renewal from another source does not change it. The
  source id needs no formula check: it comes from the operator's sources module, not from
  a visitor.
- `ExportNewsletterContacts.execute(period, send_to: Email | None = None) -> ExportFile`
  (inbound port `ExportNewsletterContactsPort`, on `UseCases`): opens a unit of work,
  reads `with_active_consent(NEWSLETTER, period.start(clock.now()))`, builds the file and
  never commits. With `send_to`, it also sends the file through `EmailSender` as an
  `OutgoingEmail` with one attachment and short text and HTML bodies giving the count and
  the period. `EmailNotSent` is raised again to the caller. The recipient is already an
  `Email`: the command line parses it, so a wrong address stops the command before
  anything is built.

Alternatives:

- **The use case returns the file, the CLI adapter sends the email**: rejected, an
  inbound adapter must not write through an outbound port.
- **Two use cases, one to export and one to send**: rejected. The need is one CSV export,
  delivered in one of two ways; two use cases repeated the query, and one may not call the
  other (README, "Use case or application service?").

### D5. Attachments in `OutgoingEmail`

`OutgoingEmail.attachments: tuple[Attachment, ...] = ()`, with `Attachment(filename,
media_type, content: bytes)`. `SmtpEmailSender` adds each one to the `EmailMessage`
(`add_attachment`). The email actions build no attachment and are unchanged.

### D6. CLI inbound adapter and entry point

- `adapters/inbound/newsletter_export/cli.py`: `export_newsletter(build_export, argv)`
  parses `--since`, `--last-days` (mutually exclusive) and `--send-to` with
  `argparse` before building anything, so an invalid option needs no configuration. Then
  it calls `ExportNewsletterContacts` with the `--send-to` address, and writes the file to
  standard output when there is none; logs `newsletter exported` with
  `count` (and `sent: true/false`), never an address. `--send-to` is parsed with
  `Email.parse`: an invalid address exits with status 2, naming `--send-to` without
  repeating the value. `EmailNotSent` exits with status 1 and its summary; any other
  error while exporting is logged with `log_unhandled_error` (no message) and exits with
  status 1. An error while building the use case (missing setting) is not caught, like
  in the worker: it holds no stored data and its message tells what to fix.
- `export_newsletter.py`, next to `worker.py`: `main()` hands `lambda:
  bootstrap().use_cases.export_newsletter_contacts` to the adapter. Script `dispytchr-export-newsletter`. It joins the
  composition root list of `tests/architecture/test_dependency_rule.py`.

The file is fully built before the first byte is written or sent, so a failure never
leaves half a file.

### D7. `make export-newsletter`

`make export-newsletter [SINCE=…] [LAST_DAYS=…] [SEND_TO=…]` runs the command with the
`.env` settings, with `@` so make does not echo the command into the output. Locally,
`SEND_TO` sends to Mailpit like the other emails of `make dev`.

## Risks / Trade-offs

- [CSV injection] The addresses come from a public form, and `Email` accepts an address
  such as `=HYPERLINK(...)@example.com`. A spreadsheet that opens the file would run it
  as a formula → `NewsletterExportFile` leaves out any address starting with `=`, `+` or `-`
  (`@`, tab and carriage return are already refused by `Email`). Not prefixed with `'`:
  that would change the address the platform imports. Such an address is not a real
  subscriber, so nothing useful is lost.

- [Personal data by email] The file crosses the SMTP server and stays in a mailbox →
  documented: send it only to the operator, delete it after the import.
- [Unsubscribed in Substack] A contact who unsubscribed in Substack is listed again if the
  period covers their old consent → documented: a weekly job with `--last-days 7` lists
  only new and renewed consents; a contact listed again has consented again.
- [Missed week] A job that fails one week leaves those consents out of the next
  `--last-days 7` → the failed job is visible in the scheduler; run it again with
  `--since` the last successful day.
- [Wiring cost] `bootstrap()` builds every adapter for a short command → accepted: nothing
  connects until used, and the job has the same settings as the API.
