## Why

Visitors can tick a box to receive the newsletter, and dispytchr stores that consent, but
nothing adds them to the newsletter: the operator has to copy addresses by hand.
dispytchr should subscribe a consenting contact to the newsletter platform as a follow-up
action, the same way it sends an email. Substack comes first; other outputs (Notion…)
will follow the same pattern.

## What Changes

- New action type **newsletter subscription**: subscribes the contact to a newsletter
  publication declared by the source.
- It runs only for a contact who has an active newsletter consent. A request without
  consent, from a contact who never gave it, queues nothing for that action.
- First provider: **Substack**, through the subscribe endpoint that its public signup
  form uses. Substack has no documented API to add a subscriber, so the change starts
  with a spike that checks the endpoint works from a server.
- Actions are routed to the right executor by their type (email or newsletter).
- Requires `add-async-action-dispatch`: the call to Substack runs in the worker, with its
  retries, never during the visitor's request.

## Capabilities

### New Capabilities

- `newsletter-subscription`: declaring a newsletter subscription action on a source, the
  consent it requires, and how a subscription succeeds or fails.

### Modified Capabilities

None. Queuing, retries, cooldown and recorded attempts work as `action-dispatch`
describes for any action.

## Impact

- **Layers**: domain (`NewsletterSubscriptionAction`, "does this action apply to this
  contact?"), application (port `NewsletterProvider`, executor, routing of actions by
  type, `CaptureRequest` queues only the actions that apply), new outbound adapter
  `adapters/outbound/substack/`, `bootstrap.py`.
- **New ports**: `NewsletterProvider` (`subscribe(email, publication)`).
- **New dependencies**: none (stdlib `urllib.request` for one POST).
- **GDPR**: the address of a consenting contact is sent to Substack, which then holds it
  and sends its own confirmation or welcome email. The operator must name Substack in
  the privacy notice and the consent wording (and bump `consent_wording_version` if the
  wording changes). Contacts without newsletter consent are never sent. Unsubscribing
  happens in Substack and is not synced back to dispytchr; the stored consent proof stays
  as the record of what was granted. Attempts and logs hold no address.
- **Risk**: the Substack endpoint is undocumented and may change, be rate limited, or ask
  for a captcha; using it may conflict with Substack's terms. The spike decides whether
  to go on. Failures show as failed attempts after the worker's retries.
- **Out of scope**: Notion and other outputs, syncing unsubscriptions back, importing
  existing contacts, a consent-free "lead" export.
