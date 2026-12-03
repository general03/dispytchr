## 1. Domain

- [x] 1.1 `NotificationAction(name)` with a `cooldown` property returning `None`, `type Action = EmailAction | NotificationAction`; `DispatchPolicy` and `DeclaredSources` name checks cover both types (unit tests in `tests/unit/domain/test_action.py`: empty name rejected, duplicate name across types rejected, no cooldown)
- [x] 1.2 `Contact.consented_through(purpose, request_id)` (unit tests in `test_contact.py`: proof of that request, proof of another request only, renewed consent, no consent)

## 2. Application

- [x] 2.1 Outbound port `TeamNotifier` and `NotificationNotSent`; `FakeTeamNotifier` in `tests/unit/fakes.py` that records texts and can fail with a summary
- [x] 2.2 `ActionDispatcher.run(action, request, contact)`; `RunPendingActions` passes the request and skips the cooldown lookup when `action.cooldown` is `None`; `FakeActionDispatcher` updated (unit tests in `test_run_pending_actions.py`: two requests of the same contact both notified with no `skipped` attempt; email cooldown tests unchanged)
- [x] 2.3 `NotificationActionExecutor` (unit tests: message `yes` and `no`, `no` when the consent came from an earlier request, no email address in the text, `NotificationNotSent` becomes `ActionFailed` with the same summary, start-up fails naming source and action when the notifier is `None`, no notification action and no notifier is fine)
- [x] 2.4 `EmailActionExecutor` checks and runs only `EmailAction`s (existing tests pass; a source with a notification action does not fail the template check)
- [x] 2.5 `ActionRouter` hands each action to its executor (unit tests: email to the email executor, notification to the notification executor, `ActionFailed` passes through)

## 3. Outbound adapters

- [x] 3.1 `adapters/outbound/slack/webhook_notifier.py` `SlackWebhookNotifier` (integration tests in `tests/integration/adapters/slack/` against a local `http.server` in a thread: JSON body `{"text": ...}` and content type, `200` succeeds, `404` gives `notification refused: http 404`, a slow server gives `notification timeout`, a closed port gives `notification unreachable`, the URL never appears in a summary nor in `repr`)
- [x] 3.2 `InstrumentedActionDispatcher` forwards the request and sets `dispytchr.action.template` only for an `EmailAction` (telemetry tests: span and duration recorded for a notification action, no template attribute)

## 4. Wiring

- [x] 4.1 `Settings.slack_webhook_url` from `DISPYTCHR_SLACK_WEBHOOK_URL`, `repr=False` (unit tests: unset is empty, `https` accepted, `http://` and a value without host rejected with a message that does not repeat the value)
- [x] 4.2 `bootstrap.py` builds the notifier when the URL is set, wires `NotificationActionExecutor`, `EmailActionExecutor` and `ActionRouter` inside `InstrumentedActionDispatcher`, `_log_start` logs `team_notification` without the URL (unit test: bootstrap fails naming source and action with a notification action and no URL; architecture test still green)
- [ ] 4.3 End-to-end check: `make local` with a test sources module that adds a `NotificationAction` and `DISPYTCHR_SLACK_WEBHOOK_URL` pointing to a real test webhook; one submission with consent and one without post `New request on <source> (newsletter: yes)` then `(newsletter: no)` in the channel; a wrong webhook gives `failed` attempts after the retries

## 5. Documentation and check

- [x] 5.1 README (the notification action, creating a Slack incoming webhook, `DISPYTCHR_SLACK_WEBHOOK_URL`, what the message contains and does not), docs/architecture.md (`TeamNotifier` port, Slack adapter, `ActionRouter`, changed `ActionDispatcher`), CHANGELOG `[Unreleased]` Added
- [ ] 5.2 `make check` passes (ruff check, ruff format, mypy strict, pytest with coverage); pre-existing failures named and compared with `HEAD`
