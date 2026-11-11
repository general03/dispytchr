## Context

`add-request-capture` (prerequisite, archived first) gives a `CaptureRequest` use case
that stores contact, request and consent and answers `201`. For a signup form that
promises something by email, the email is the only delivery channel, so its failure must
be visible to the visitor.

## Goals / Non-Goals

**Goals**

- Send the email of a source right after the capture.
- Keep the switch to asynchronous dispatch a matter of replacing an adapter, not of
  rewriting the use case or the HTTP contract.
- Keep each user's sources and templates outside the open-source repository.

**Non-Goals**

- Retries, outbox, worker, CLI replay, CRM.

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

The visitor may have no other way to get what the email brings, so a silent `201` would
lose them. `503` lets the calling page ask them to retry in a moment. Resubmitting creates a new request
for the same contact (dedup by email) and retries the actions.
*Alternative*: `201` and manual replay. Rejected: the visitor would wait for an email
that never comes.

### D3. Dispatch policy declared with the source, in Python

Following D3 of `add-request-capture`, actions are declared on the `Source`, in the
sources module (D10):

```python
Source(
    id=SourceId("example-signup"),
    # ... capture settings from add-request-capture
    actions=(
        EmailAction(
            name="send-welcome",
            template="welcome",
            cooldown=timedelta(hours=1),
            parameters={"link_url": "https://www.example.org/welcome"},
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

`<name>.txt` (starting with a `Subject:` line) and `<name>.html`, with `$link_url`-style
placeholders, read from the templates directory (D10). The repository ships
`adapters/outbound/email/templates/welcome.{txt,html}` as an example. Enough for one transactional message; Jinja2 only if templates grow
logic.

### D6. Links are parameters, files stay elsewhere

When an email brings a file, it carries a permanent link held as an action parameter:
no storage port, no signed URL, no attachment. The hosting provider can change without
code changes.

### D7. Mailpit for development and integration tests

A Mailpit container receives SMTP in dev and in integration tests; tests assert on the
received message through its HTTP API. Covers TLS-less SMTP; STARTTLS is checked on the
real provider during the deliverability test.

### D8. Per-contact cooldown, computed from recorded attempts

The `Origin` check and the per-IP rate limit do not stop a script that changes IP and
sets the header itself. Once each submission sends an email, such a script could flood
a third-party mailbox. Each `EmailAction` therefore declares a `cooldown`
(`timedelta(hours=1)` for the example `send-welcome`). Before running an action, the use case asks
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
`skipped` attempts or of 429 answers. Plan: Cloudflare Turnstile widget on the calling
page, token sent in the body and verified server-side in `get_protected_source`,
enabled per source.
*Alternative*: hCaptcha, same integration.

### D10. Your sources and templates live outside the repository

dispytchr is open source, and each user serves their own sources. Two outbound adapters
read them: `in_memory/sources_module.load_sources` imports the module named by
`DISPYTCHR_SOURCES_MODULE` (any importable module with a `SOURCES` tuple of `Source`),
and `email/templates.load_templates` reads the templates of `DISPYTCHR_TEMPLATES_DIR`.
`bootstrap.py` only passes them the settings. Both settings are required, with no
default: a forgotten setting in production must not silently serve the example, and your
sources must not silently pick up an example template of the same name. `make dev` sets
both to the neutral example shipped in the repository (`dispytchr.sources`,
`adapters/outbound/email/templates/`), so it works out of the box. A module that cannot
be imported, an empty or wrongly typed `SOURCES`, or a missing templates directory stops
the application and names the culprit. Since the cooldown
looks up attempts by action name across all sources, the domain value object
`DeclaredSources` (used by every `SourceCatalog`) rejects an action name declared by two
sources, as it rejects duplicate source identifiers.
*Alternatives*: a YAML or JSON file (rejected: loses the mypy check and the value
objects' validation of D3); a private fork holding the user's `sources.py` (rejected:
every upstream change has to be merged by hand).

## Risks / Trade-offs

- **SMTP latency is on the visitor's request** (typically < 2 s, bounded at 10 s) →
  the calling page shows a loading state; asynchronous dispatch is the long-term fix.
- **Resubmission resends all actions**, including those that had succeeded → harmless
  with a single email action; must be revisited when CRM actions arrive (idempotency).
- **Deliverability**: a new sender domain can land in spam → SPF, DKIM and DMARC, and a
  test on the main mailbox providers, before going live.
- **Email bombing of a third party**: a script submits someone else's address → at most
  one email per action, address and cooldown (D8), plus the per-IP limit; CAPTCHA if
  abuse shows up (D9).
- **A visitor who did not receive the email and resubmits within the cooldown gets
  nothing new** → the calling page tells them to check their spam folder; a failed send
  does not start the cooldown, so real delivery errors can still be retried.
- **A sources module runs code at startup** → it is chosen by whoever runs dispytchr,
  like any other code they deploy; it is never read from a request.

## Migration Plan

1. Write your sources module and templates outside the repository (copy the example).
2. Deploy dispytchr with `DISPYTCHR_SOURCES_MODULE`, `DISPYTCHR_TEMPLATES_DIR` and the
   `DISPYTCHR_SMTP_*` settings, run migrations (`0002` adds `action_attempts`).
3. Configure SPF/DKIM/DMARC for the sender domain, send test emails, check spam scores.
4. Point your form to `POST /sources/{source_id}/requests` and handle `201`, `422`,
   `429` and `503`.

## Open Questions

- Cooldown duration: 1 hour in the example, chosen per action.
