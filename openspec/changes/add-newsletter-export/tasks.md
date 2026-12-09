## 1. Application

- [x] 1.1 Outbound `ContactRepository.with_active_consent(purpose, since)`; fake in `tests/unit/fakes.py` with the same filter and order (purpose, a proof at or after `since`, ordered by first proof)
- [x] 1.2 `ExportPeriod` (unit tests: since a day at UTC midnight, last days from now, none, both rejected, last days below 1 rejected, description for the subject)
- [x] 1.3 `Attachment` and `OutgoingEmail.attachments` (default empty; existing email tests unchanged)
- [x] 1.4 `NewsletterExportFile` (unit tests: header only, one line per address in order, filename with the day, count)
- [x] 1.5 `ExportNewsletterContacts` and its inbound port (unit tests: consenting only, renewed listed once, period applied, nobody consented, no commit and no email without a recipient)
- [x] 1.6 Sending with `send_to` (unit tests with `FakeEmailSender`: one email with the attachment, count and period in the subject, empty export still sent, `EmailNotSent` raised again)
- [x] 1.7 Expose the use case on `UseCases`
- [x] 1.8 `NewsletterExportFile` leaves out the addresses starting with `=`, `+` or `-` (unit tests: each character left out, count without them, an address with the character elsewhere kept)
- [x] 1.9 `source` column: `Consent.granted_from` (source of the first proof) and the header `email,source` in `NewsletterExportFile` (unit tests: `granted_from` kept after a renewal from another source; file lines `email,source`; use case lists the first source of a consent renewed from another source); README, docs/architecture.md and CHANGELOG updated

## 2. Outbound adapters

- [x] 2.1 `SqlContactRepository.with_active_consent` (integration tests: other purpose or no consent left out, `since` on the boundary instant, renewal after `since`, order by first proof, consents rebuilt)
- [x] 2.2 `SmtpEmailSender` adds the attachments (integration test with Mailpit: the CSV attachment arrives with its filename and content; an email without attachment is unchanged)

## 3. Inbound adapter

- [x] 3.1 `adapters/inbound/newsletter_export/cli.py`: options parsed before building the use cases, CSV on the output or email with `--send-to`, `newsletter exported` log with the count and no address, errors and exit statuses of D6 (unit tests on fake use cases for each scenario of the spec)
- [x] 3.2 Architecture test: the new adapter and entry point follow the dependency rule

## 4. Wiring and running

- [x] 4.1 `export_newsletter.py` entry point using `bootstrap`, `dispytchr-export-newsletter` script in `pyproject.toml` (unit test like `tests/unit/test_worker.py`)
- [x] 4.2 `make export-newsletter [SINCE=…] [LAST_DAYS=…] [SEND_TO=…]`
- [x] 4.3 End-to-end check: `make local`, one request with consent and one without, `make export-newsletter` lists only the consenting address; `SEND_TO=owner@example.org` delivers the email with the CSV to Mailpit; `LAST_DAYS=1` lists it too, `SINCE` set to tomorrow lists nobody

## 5. Documentation

- [x] 5.1 README (the command and its options, importing in Substack, running it as a scheduled job with `--last-days 7 --send-to`, deleting the file after import), docs/architecture.md (ports, attachments, the new inbound adapter, entry point), CHANGELOG `[Unreleased]`
- [ ] 5.2 `make check` green, then `/code-review`
