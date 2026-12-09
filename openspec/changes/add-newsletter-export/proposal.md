## Why

Visitors can tick a box to receive the newsletter, and dispytchr stores that consent, but
nothing brings them to the newsletter: the operator copies addresses by hand. Subscribing
them automatically is not possible with Substack: a spike showed that its subscribe
endpoint is behind Cloudflare bot protection, which rejects any call from a server.
Substack does accept a CSV list of subscribers in its dashboard (Subscribers, Import).
dispytchr should produce that list and bring it to the operator.

dispytchr may run where nobody can open a shell and its database is private (a serverless
container, for example). So the list must reach the operator without a shell or a
database access: by email, from a command that a scheduler can run.

## What Changes

- New command `dispytchr-export-newsletter` that lists, as CSV, every contact with an
  active newsletter consent: two columns, `email` and `source` (the source of the request
  that first granted the consent), with a header line. The source tells the operator
  where each subscriber came from (a form, a backend…).
- It writes the CSV on standard output, or with `--send-to ADDRESS` sends it as an
  attachment of an email to that address, through the SMTP server dispytchr already uses.
- Period: `--since YYYY-MM-DD` (consent granted or renewed on or after that day, UTC) or
  `--last-days N` (the last N days, for a scheduled run); without either, every
  consenting contact.
- Email attachments in the email sender (needed for the export file).
- `make export-newsletter [SINCE=YYYY-MM-DD | LAST_DAYS=N] [SEND_TO=ADDRESS]`.
- The export reads only: it records nothing and changes no contact.

## Capabilities

### New Capabilities

- `newsletter-export`: which contacts the newsletter export lists, in which format, how the
  period selects them, and how the file reaches the operator.

### Modified Capabilities

None. Consent is still recorded as `contact-store` describes, and the email actions are
unchanged.

## Impact

- **Layers**: application (a use case, an application service that builds the export
  file, an export period), outbound PostgreSQL adapter (one query on `consents`), outbound
  SMTP adapter (attachments), new inbound CLI adapter next to the worker, new composition
  root entry point, `pyproject.toml` script, `Makefile`.
- **New ports**: inbound `ExportNewsletterContactsPort`;
  outbound `ContactRepository.with_active_consent(purpose, since)`.
- **Changed port**: `OutgoingEmail` gets optional `attachments` (filename, media type,
  content); existing emails are unchanged.
- **New dependencies**: none (stdlib `csv`, `argparse`, `email`).
- **GDPR**: the export holds the email addresses of contacts who gave newsletter consent,
  the purpose of that consent, and only their address and the identifier of the source
  that first collected the consent (no new personal data: it is already stored with the
  consent proof). Sent by email, the file crosses the
  operator's SMTP server and stays in the recipient's mailbox: the operator sends it only
  to themselves, deletes it after the import, and names the newsletter platform in the
  privacy notice and the consent wording (bumping `consent_wording_version` if the wording
  changes). Logs hold the number of exported contacts, never an address (neither the
  contacts' nor the recipient's). No IP is involved.
- **Operations**: run it by hand, or from a scheduler next to dispytchr (for example a
  weekly job with `--last-days 7 --send-to ...`). The deployment of that job lives outside
  this repository. Unsubscribing happens in the newsletter platform and is not synced back.
- **Out of scope**: pushing to Substack or another platform, other columns (every source
  of a renewed consent, the wording version…), withdrawing
  consent, an HTTP endpoint for the export, remembering the date of the last export,
  other ways to deliver the file (object storage…).
- **Replaces** `add-newsletter-subscription`, which planned to subscribe contacts to
  Substack as an action: it stopped at its spike (no-go, see design.md D1) and was
  dropped.
