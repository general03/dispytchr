## Context

`add-request-capture` (prerequisite, archived first) gives a `CaptureRequest` use case
that stores contact, request and consent and answers `201`. The landing page will stop
offering the PDF in the browser: the email is the only delivery channel, so its failure
must be visible to the visitor.

## Goals / Non-Goals

**Goals**

- Deliver the ebook by email right after the capture.
- Keep the switch to asynchronous dispatch a matter of replacing an adapter, not of
  rewriting the use case or the HTTP contract.
- Cut the landing page over from Mailchimp.

**Non-Goals**

- Retries, outbox, worker, CLI replay, CRM, Substack.

## Flow

```
CaptureRequest.execute(cmd)
  ├─ (capture, committed: unchanged)
  ├─ actions = source.dispatch_policy.actions_for(request)      domain
  ├─ for action in actions:
  │     last = uow.attempts.last_success(contact.id, action.name)   cooldown check
  │     if last within action.cooldown: outcome = skipped           domain
  │     else: outcome = dispatcher.run(action, request, contact)   ActionDispatcher port
  │     with uow: uow.attempts.add(ActionAttempt(...)); uow.commit()
  └─ returns CaptureResult(request_id, any_failed)

HTTP router: not any_failed → 201 SubmissionResponse, else → 503 SubmissionFailedResponse
```

`ActionDispatcher` routes an action to its executor; v1 has one executor,
`EmailActionExecutor`, which renders the template and calls the `EmailSender` port.
`bootstrap.py` wires `SmtpEmailSender` with settings from the environment.

## Decisions

### D1. Synchronous dispatch behind an `ActionDispatcher` port

The use case only knows "run these actions and tell me the outcome". v1 runs them
inline. The future asynchronous version will enqueue them in the same transaction as
the capture (outbox) and answer `202`; that is a new adapter plus a contract change
then, not now.
*Alternative*: outbox from day one. Rejected by product decision: simpler v1.

### D2. Failure answers `503`, capture is kept

The visitor has no other way to get the ebook, so a silent `201` would lose them. `503`
lets the landing page say "réessaie dans un instant". Resubmitting creates a new request
for the same contact (dedup by email) and retries the actions.
*Alternative*: `201` and manual replay. Rejected: the visitor would wait for an email
that never comes.

### D3. Dispatch policy declared with the source, in Python

Following D3 of `add-request-capture`, actions are declared on the `Source` in
`src/dispytchr/sources.py`:

```python
Source(
    id=SourceId("solid-ebook"),
    # ... capture settings from add-request-capture
    actions=(
        EmailAction(
            name="send-ebook",
            template="ebook-solid",
            parameters={"ebook_url": "https://<external-storage>/ebook-solid-python.pdf"},
        ),
    ),
)
```

`DispatchPolicy` is the domain view of `Source.actions`. Types and required fields are
checked by mypy. What mypy cannot see (the template exists, its `$placeholders` are all
provided by `parameters`) is checked when `bootstrap.py` builds the email executor, and
by a unit test that builds the whole catalog, so a broken declaration fails in CI.

### D4. SMTP with stdlib `smtplib`

`SmtpEmailSender` uses `smtplib.SMTP` + `starttls()` (or `SMTP_SSL`), credentials and
host from `DISPYTCHR_SMTP_*` variables, timeout 10 s. Messages are built with
`email.message.EmailMessage` (text + HTML alternative) and a `Message-ID` on the sender
domain. Stdlib covers the need; no runtime dependency.
*Alternatives*: `aiosmtplib` (pointless with synchronous use cases), a provider HTTP API
(possible later as another `EmailSender` adapter).

### D5. Templates with `string.Template`, versioned in the repository

`adapters/outbound/email/templates/ebook-solid.{txt,html}` with `$ebook_url`
placeholders. Enough for one transactional message; Jinja2 only if templates grow
logic.

### D6. Ebook on external storage, permanent public link

dispytchr only holds the URL as configuration: no storage port, no signed URL. The
hosting provider can change without code changes.

### D7. Mailpit for development and integration tests

A Mailpit container receives SMTP in dev and in integration tests; tests assert on the
received message through its HTTP API. Covers TLS-less SMTP; STARTTLS is checked on the
real provider during the deliverability test.

### D8. Per-contact cooldown, computed from recorded attempts

The `Origin` check and the per-IP rate limit do not stop a script that changes IP and
sets the header itself. Once each submission sends an email, such a script could flood
a third-party mailbox. Each `EmailAction` therefore declares a `cooldown`
(`timedelta(hours=1)` for `send-ebook`). Before running an action, the use case asks
`ActionAttemptRepository.last_success(contact_id, action_name)`; within the cooldown the
action is not run and the attempt is recorded as `skipped`. The decision ("is this
attempt within the cooldown?") is a domain rule; the lookup joins `action_attempts` to
`customer_requests`, so attempts still store no address.

The submission answers `201` when an action is skipped, as when it is sent: a different
answer would let anyone check whether an address is already known.
*Alternatives*: an in-memory limiter keyed by email in the HTTP adapter, like the
per-IP one. Rejected: it loses its state on restart, and "do not send the same email
twice within an hour" is a business rule, not an HTTP protection. Answering `429`
within the cooldown. Rejected: it reveals known addresses.

### D9. No CAPTCHA in v1, documented response plan

`Origin` is set by browsers and cannot be changed by page scripts, so it stops abuse
coming through another site, but any non-browser client can forge it. A CAPTCHA is the
only real barrier against scripts. Not built now (YAGNI): the per-IP limit, the
honeypot and the per-contact cooldown bound the damage. Trigger: unusual volumes of
`skipped` attempts or of 429 answers. Plan: Cloudflare Turnstile widget on the landing
page, token sent in the body and verified server-side in `get_protected_source`,
enabled per source.
*Alternative*: hCaptcha, same integration.

## Risks / Trade-offs

- **SMTP latency is on the visitor's request** (typically < 2 s, bounded at 10 s) →
  the landing page shows a loading state; asynchronous dispatch is the long-term fix.
- **Resubmission resends all actions**, including those that had succeeded → harmless
  with a single email action; must be revisited when CRM actions arrive (idempotency).
- **Deliverability**: a new sender domain can land in spam → SPF, DKIM, DMARC and a test
  on Gmail, Outlook and Proton before cutover.
- **Email bombing of a third party**: a script submits someone else's address → at most
  one ebook email per address per hour (D8), plus the per-IP limit; CAPTCHA if abuse
  shows up (D9).
- **A visitor who did not receive the email and resubmits within the hour gets nothing
  new** → the landing page tells them to check their spam folder; a failed send does
  not start the cooldown, so real delivery errors can still be retried.
- **The PDF stays reachable by anyone with the link** → accepted: the ebook is free; the
  goal is collecting verified emails, not protecting the file.

## Migration Plan

1. Deploy dispytchr with `add-request-capture` and this change on its public host, run
   migrations.
2. Upload the PDF to external storage and set `ebook_url`.
3. Configure SPF/DKIM/DMARC, send test emails, check spam scores.
4. Cut the landing page over (tasks section 6).
5. Rollback: revert `index.html` in `ebook-solid`; Mailchimp still works and contacts
   captured meanwhile stay in dispytchr.

## Open Questions

- Storage provider for the PDF and SMTP provider (configuration only).
- Cooldown duration: 1 hour proposed for `send-ebook`.
- Exact French wording of the email and of the consent checkbox (fixes
  `consent_wording_version`).
