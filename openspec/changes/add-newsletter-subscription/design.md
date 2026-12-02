## Context

After `add-async-action-dispatch`, each action of a source is queued with the capture
and run by the worker through the `ActionDispatcher` port, which `EmailActionExecutor`
implements today. `type Action = EmailAction`. Consent is stored on the `Contact`
(`active_consent(ConsentPurpose.NEWSLETTER)`), opt-in only.

Substack offers no documented API to add a subscriber. Its signup form posts the address
to `https://<publication>/api/v1/free`. This works without a key, but it is undocumented,
may be rate limited or protected by a captcha, and may conflict with Substack's terms.

## Goals / Non-Goals

**Goals:**

- Subscribe consenting contacts to a newsletter, as a follow-up action with retries.
- Never send a non-consenting contact's address to the platform.
- Keep the newsletter provider behind a port, so another platform is another adapter.

**Non-Goals:**

- Notion or other outputs (next changes, same pattern).
- Syncing unsubscriptions from Substack, importing existing subscribers.

## Decisions

### D1. Spike first, and stop if the endpoint is not usable

Before any code, call the endpoint by hand from a local machine and from the production
container: a new address, an address already subscribed, then about ten calls in a row.
Record the answers (status, body), whether Substack sends a confirmation email, and
whether a captcha or a block appears. If it does not work from the server, stop this
change and revisit the provider (a platform with an API) instead of working around a
block.

### D2. A new action type that applies only to consenting contacts

`NewsletterSubscriptionAction(name, publication, cooldown)` in the domain, next to
`EmailAction`; `type Action = EmailAction | NewsletterSubscriptionAction`. Each action
answers `applies_to(contact) -> bool`: always `True` for an email, `True` only with an
active newsletter consent for a subscription. `CaptureRequest` queues an action only if
it applies, once the consent of the request is recorded on the contact.

Alternatives:

- **A generic `requires_consent` field on every action**: more flexible, but no current
  action needs it except the newsletter, and forgetting it on a newsletter action would
  break the opt-in. Making it part of the type makes the mistake impossible.
- **Queue always, decide in the worker, record `skipped`**: one more meaning for
  `skipped` (today: "within the cooldown"), and an attempt row for every non-consenting
  visitor. Consent cannot be withdrawn today, so the decision at capture time is final.

### D3. Port `NewsletterProvider` and an application executor

- Outbound port `NewsletterProvider.subscribe(email: Email, publication: str) -> None`,
  raising `NewsletterSubscriptionFailed(summary)`.
- `NewsletterActionExecutor` (application service) turns that error into `ActionFailed`.
- `ActionRouter` (application service) implements `ActionDispatcher` and hands each action
  to the executor of its type. `bootstrap.py` builds the router with both executors.

Alternative: one executor that knows every action type. Rejected: it would depend on
every provider port and grow with each new output.

### D4. Substack adapter with the standard library

`adapters/outbound/substack/provider.py`: `SubstackNewsletterProvider` posts JSON
`{"email": ...}` to `https://{publication}/api/v1/free` with `urllib.request`, a 10 second
timeout and a plain `User-Agent` naming dispytchr. Success: a `2xx` answer, including the
answer for an address already subscribed (the exact answer is confirmed by the spike).
Summaries: `newsletter http <code>`, `newsletter timeout`, `newsletter connection error`.
No address in the summary or the logs.

Alternative: `httpx`. Rejected: it is only a dev dependency today, and one POST does not
justify a runtime dependency.

### D5. Declaration and validation

The publication is declared in the operator's sources module, like a template name:

```python
NewsletterSubscriptionAction(
    name="join-newsletter",
    publication="example.substack.com",
    cooldown=timedelta(days=30),
)
```

The domain checks that `publication` is a bare host name. No secret is needed. The
shipped example source does not declare one, so `make dev` never calls Substack; the
example module shows it in a comment.

## Risks / Trade-offs

- [Undocumented endpoint] Substack can change or block it at any time → failed attempts
  after the retries, visible in logs and metrics; the email action is not affected. The
  spike (D1) is the go/no-go.
- [Terms of use] Automating the signup form may go against Substack's terms → the
  operator decides; the README states it.
- [Double email] Substack sends its own welcome or confirmation email after the ebook
  email → expected; the operator can adjust the Substack welcome email.
- [One server IP] All signups come from the same IP → Substack may rate limit; the
  cooldown avoids repeated calls for the same contact, and retries spread the rest.

## Open Questions

- Does Substack answer differently for an address already subscribed (to treat it as a
  success)? Answered by the spike.
