## Why

After `add-request-capture`, dispytchr stores contacts but does nothing with them. To
replace Mailchimp on the SOLID ebook landing page, it must deliver the ebook. Delivery
is by email only: the landing page no longer offers the PDF in the browser, so every
contact has proven that its address works, and the list stays clean.

## What Changes

- Each source declares the actions to run after a capture (dispatch policy). For
  `solid-ebook`: send the ebook email.
- Actions run synchronously right after the capture is committed; every attempt is
  recorded on the request.
- New email action sent over SMTP: transactional message with a permanent link to the
  ebook hosted on external storage, no attachment, sent whether or not the contact
  consented to the newsletter.
- Each `email` action declares a cooldown: a contact who received that email
  successfully within the cooldown (1 hour for `send-ebook`) is not sent it again. This
  stops a script from using the form to flood a third-party mailbox.
- **BREAKING (HTTP contract)**: a submission whose actions fail now answers
  `503 Service Unavailable`; the capture itself is still stored.
- Cutover of the landing page (repository `ebook-solid`) from Mailchimp to dispytchr.

## Capabilities

### New Capabilities

- `action-dispatch`: deciding which actions follow a request, running them, recording
  their outcome, and the ebook email action.

### Modified Capabilities

- `request-capture`: the submission response now depends on the outcome of the
  dispatched actions (`201` only when all succeed, `503` otherwise).

## Impact

- **Layers**: domain (`DispatchPolicy`, `ActionAttempt`), application (`CaptureRequest`
  calls the dispatcher after commit), new outbound SMTP adapter, configuration,
  `bootstrap.py`.
- **New ports**: `EmailSender`, `ActionAttemptRepository` (on the unit of work).
- **New dependencies**: none at runtime (stdlib `smtplib`, `email`, `string.Template`);
  dev: a Mailpit container for local dev and integration tests.
- **GDPR**: the ebook email is a transactional message requested by the visitor (legal
  basis: performance of the request), so it does not require newsletter consent.
  Action attempts store no email body and no address, only the request id and an error
  summary. The per-contact cooldown protects people whose address is submitted by
  someone else from receiving repeated emails.
- **Infrastructure**: SPF, DKIM and DMARC for the sender domain; public hosting of
  dispytchr; ebook PDF uploaded to external storage with a
  permanent public URL.
- **Out of scope**: asynchronous dispatch with retries (outbox + worker), CLI replay of
  failed attempts, CRM actions, Mailchimp import (`add-contact-import`), Substack sync.
  A CAPTCHA is not built now: the plan is documented in design.md (D9) and applies only
  if abuse shows up in the recorded attempts.
