## 1. Spike and prerequisites

- [ ] 1.1 `add-async-action-dispatch` is applied and archived
- [ ] 1.2 Spike (D1): call `https://<publication>/api/v1/free` from a local machine and from the production container (new address, address already subscribed, ten calls in a row); write the answers and the go/no-go in design.md. Stop the change on a no-go

## 2. Domain

- [ ] 2.1 `NewsletterSubscriptionAction` (name, publication as a bare host name, cooldown) with validation; `Action` union (unit tests: valid, empty publication, URL instead of host name)
- [ ] 2.2 `applies_to(contact)` on every action: email always, newsletter only with an active newsletter consent (unit tests)

## 3. Application

- [ ] 3.1 Outbound port `NewsletterProvider` and `NewsletterSubscriptionFailed`; fake in `tests/unit/fakes.py` (accepts, fails with a summary)
- [ ] 3.2 `NewsletterActionExecutor` (unit tests: success, failure becomes `ActionFailed` with the summary)
- [ ] 3.3 `ActionRouter` implementing `ActionDispatcher` by action type (unit tests: each type reaches its executor)
- [ ] 3.4 `CaptureRequest` queues only the actions that apply (unit tests: box ticked, not ticked and never consented, not ticked but consented before; email still queued in every case)

## 4. Outbound adapter

- [ ] 4.1 `SubstackNewsletterProvider` with `urllib.request`, 10 s timeout, summaries without address (integration tests against a local HTTP stub: 2xx, already subscribed, 429, 500, timeout, connection refused)

## 5. Wiring and documentation

- [ ] 5.1 `bootstrap.py`: build the router with the email and newsletter executors
- [ ] 5.2 Commented newsletter action in the example sources module; README (declaring the action, Substack caveats, GDPR notes for operators), docs/architecture.md (router, new port), CHANGELOG `[Unreleased]`
- [ ] 5.3 End-to-end check with the worker: a consenting request subscribes a test address to a test publication; a non-consenting one queues nothing for the action
- [ ] 5.4 `make check` green
