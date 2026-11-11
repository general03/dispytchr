    ## 1. Domain

- [x] 1.1 `Action` value objects (`EmailAction` with name, template, parameters, cooldown) and `DispatchPolicy` on `Source` (unit tests)
- [x] 1.2 `ActionAttempt` (request id, action name, attempted_at, outcome `succeeded`/`failed`/`skipped`, error summary) and the cooldown rule "is this attempt within the cooldown?" (unit tests)

## 2. Application

- [x] 2.1 Outbound ports `ActionDispatcher`, `EmailSender`, and `ActionAttemptRepository` (with `last_success(contact_id, action_name)`) on `UnitOfWork`; fakes in `tests/unit/fakes.py`
- [x] 2.2 `CaptureRequest` runs actions after commit, skips an action within its cooldown, records every attempt, keeps going after a failure, returns `any_failed` (unit tests: no action, success, failure, storage failure means no action, skipped within the cooldown, sent after the cooldown, sent after a failed attempt)
- [x] 2.3 `EmailActionExecutor`: renders the template and calls `EmailSender` (unit tests with a fake sender)

## 3. Outbound adapters

- [x] 3.1 Example templates `welcome.txt` and `welcome.html` with `$link_url`
- [x] 3.2 Template loading and validation when the executor is built: unknown template, placeholder without matching parameter (unit tests)
- [x] 3.3 `SmtpEmailSender` with STARTTLS/SSL, timeout and error summaries; integration tests against Mailpit (sent, refused, timeout)
- [x] 3.4 Table `action_attempts` and its Alembic migration; `SqlActionAttemptRepository`, including `last_success` joined through `customer_requests` (integration tests)

## 4. HTTP inbound adapter

- [x] 4.1 `SubmissionFailedResponse` (`{"detail", "request_id"}`, in `schemas/submission_failed_response.py`) declared on the route for 503; map `any_failed = True` to it
- [x] 4.2 Integration tests for the modified `request-capture` scenarios (201 on success, 201 when skipped by the cooldown, 503 on failure with the capture kept)

## 5. Wiring and documentation

- [x] 5.1 `bootstrap.py`: `DISPYTCHR_SMTP_HOST`, `_PORT`, `_USERNAME`, `_PASSWORD`, `_SECURITY` (`starttls` or `ssl`), `_FROM`, `_TIMEOUT`
- [x] 5.2 Declare the example `send-welcome` action (cooldown 1 hour) on the example source `example-signup` in `src/dispytchr/sources.py`; extend the catalog unit test to build the email executor; Mailpit in the local dev setup (`make mail-up`)
- [x] 5.3 Update README.md, docs/architecture.md (dispatch flow), CHANGELOG.md
- [x] 5.4 `make check` green

## 6. Generic repository

- [x] 6.1 `DISPYTCHR_SOURCES_MODULE` and `DISPYTCHR_TEMPLATES_DIR` (settings; `load_sources` in `adapters/outbound/in_memory/sources_module.py`, `load_templates` in `adapters/outbound/email/templates.py`, wired by `bootstrap.py`), defaulting to the shipped example; errors name the module or the directory (unit tests)
- [x] 6.2 Action names unique across sources, with the duplicate source ids check, in the domain value object `DeclaredSources` used by `InMemorySourceCatalog` and `FakeSourceCatalog` (unit tests)
- [x] 6.3 Replace user-specific sources, templates, names and wording with neutral examples in code, tests, docs and OpenSpec artifacts
- [x] 6.4 `make check` green
