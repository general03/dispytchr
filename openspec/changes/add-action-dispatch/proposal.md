## Why

After `add-request-capture`, dispytchr stores contacts but does nothing with them. A
typical source is a signup form that promises something by email (a guide, a link, a
welcome message): dispytchr must send it. Sending by email also proves that the address
works, so the contact list stays clean.

dispytchr is open source and each user runs it with their own sources. Their sources and
email templates must therefore live outside the repository, which only ships a neutral
example.

## What Changes

- Each source declares the actions to run after a capture (dispatch policy). The example
  source `example-signup` sends a `welcome` email.
- Actions run synchronously right after the capture is committed; every attempt is
  recorded on the request.
- New email action sent over SMTP: transactional message rendered from a template and
  its parameters (e.g. a permanent link), no attachment, sent whether or not the contact
  consented to the newsletter.
- Each `email` action declares a cooldown: a contact who received that email
  successfully within the cooldown is not sent it again. This stops a script from using
  the form to flood a third-party mailbox.
- Sources come from a configurable module (`DISPYTCHR_SOURCES_MODULE`) and email
  templates from a configurable directory (`DISPYTCHR_TEMPLATES_DIR`); both are
  required, and `make dev` points them to the example shipped with dispytchr.
- **BREAKING (HTTP contract)**: a submission whose actions fail now answers
  `503 Service Unavailable`; the capture itself is still stored.

## Capabilities

### New Capabilities

- `action-dispatch`: deciding which actions follow a request, running them, recording
  their outcome, and the email action.

### Modified Capabilities

- `request-capture`: the submission response now depends on the outcome of the
  dispatched actions (`201` only when none failed, `503` otherwise); sources are read
  from a configurable module.

## Impact

- **Layers**: domain (`EmailAction`, `DispatchPolicy`, `ActionAttempt`), application
  (`CaptureRequest` calls the dispatcher after commit, `EmailActionExecutor`), new
  outbound SMTP adapter and email templates, configuration, `bootstrap.py`.
- **New ports**: `ActionDispatcher`, `EmailSender`, `ActionAttemptRepository` (on the unit
  of work).
- **New dependencies**: none at runtime (stdlib `smtplib`, `email`, `string.Template`,
  `importlib`); dev: a Mailpit container for local dev and integration tests.
- **GDPR**: the email is a transactional message requested by the visitor (legal basis:
  performance of the request), so it does not require newsletter consent. Action
  attempts store no email body and no address, only the request id and an error summary.
  The per-contact cooldown protects people whose address is submitted by someone else
  from receiving repeated emails.
- **Infrastructure** (for whoever runs it): an SMTP provider, and SPF, DKIM and DMARC
  for the sender domain.
- **Out of scope**: asynchronous dispatch with retries (outbox + worker), CLI replay of
  failed attempts, CRM actions, contact import. A CAPTCHA is not built now: the plan is
  documented in design.md (D9) and applies only if abuse shows up in the recorded
  attempts.
