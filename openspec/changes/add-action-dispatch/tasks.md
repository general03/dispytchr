    ## 1. Domain

- [ ] 1.1 `Action` value objects (`EmailAction` with name, template, parameters, cooldown) and `DispatchPolicy` on `Source` (unit tests)
- [ ] 1.2 `ActionAttempt` (request id, action name, attempted_at, outcome `succeeded`/`failed`/`skipped`, error summary) and the cooldown rule "is this attempt within the cooldown?" (unit tests)

## 2. Application

- [ ] 2.1 Outbound ports `ActionDispatcher`, `EmailSender`, and `ActionAttemptRepository` (with `last_success(contact_id, action_name)`) on `UnitOfWork`; fakes in `tests/unit/fakes.py`
- [ ] 2.2 `CaptureRequest` runs actions after commit, skips an action within its cooldown, records every attempt, keeps going after a failure, returns `any_failed` (unit tests: no action, success, failure, storage failure means no action, skipped within the cooldown, sent after the cooldown, sent after a failed attempt)
- [ ] 2.3 `EmailActionExecutor`: renders the template and calls `EmailSender` (unit tests with a fake sender)

## 3. Outbound adapters

- [ ] 3.1 Templates `ebook-solid.txt` and `ebook-solid.html` (French wording) with `$ebook_url`
- [ ] 3.2 Template loading and validation when the executor is built: unknown template, placeholder without matching parameter (unit tests)
- [ ] 3.3 `SmtpEmailSender` with STARTTLS/SSL, timeout and error summaries; integration tests against Mailpit (sent, refused, timeout)
- [ ] 3.4 Table `action_attempts` and its Alembic migration; `SqlActionAttemptRepository`, including `last_success` joined through `customer_requests` (integration tests)

## 4. HTTP inbound adapter

- [ ] 4.1 `SubmissionFailedResponse` (`{"detail", "request_id"}`, in `schemas/submission_failed_response.py`) declared on the route for 503; map `any_failed = True` to it
- [ ] 4.2 Integration tests for the modified `request-capture` scenarios (201 on success, 201 when skipped by the cooldown, 503 on failure with the capture kept)

## 5. Wiring and documentation

- [ ] 5.1 `bootstrap.py`: `DISPYTCHR_SMTP_HOST`, `_PORT`, `_USERNAME`, `_PASSWORD`, `_SECURITY` (`starttls` or `ssl`), `_FROM`, `_TIMEOUT`
- [ ] 5.2 Declare the `send-ebook` action (cooldown 1 hour) on `solid-ebook` in `src/dispytchr/sources.py` (with the real `ebook_url` once uploaded, task 6.2); extend the catalog unit test to build the email executor; Mailpit in the local dev setup (`make mail-up`)
- [ ] 5.3 Update README.md, docs/architecture.md (dispatch flow), CHANGELOG.md
- [ ] 5.4 `make check` green

## 6. Deployment and landing page cutover

- [ ] 6.1 Deploy dispytchr on its public host with PostgreSQL, run migrations
- [ ] 6.2 Upload `ebook-solid-python.pdf` to external storage, set `ebook_url`
- [ ] 6.3 Configure SPF, DKIM and DMARC for the sender domain; test delivery to Gmail, Outlook and Proton, check the spam score
- [ ] 6.4 In `ebook-solid/index.html`: replace `submitMC` (Mailchimp JSONP) with a `fetch` POST to `https://<dispytchr-host>/sources/solid-ebook/requests`
- [ ] 6.5 Add the newsletter checkbox (unchecked by default) and the hidden `website` honeypot field to both forms
- [ ] 6.6 Modal: replace the download button with "Vérifie ta boîte mail" (and your spam folder); show clear messages for 422, 429 and 503 instead of `alert()`
- [ ] 6.7 Footer: replace "En t'inscrivant, tu acceptes de recevoir des emails" with wording matching the opt-in checkbox
- [ ] 6.8 Remove `ebook-solid-python.pdf` from the landing repository
- [ ] 6.9 Keep the GA `generate_lead` event on `201`
- [ ] 6.10 End-to-end check in production: submit, receive the email, open the link; rollback plan = revert `index.html`
