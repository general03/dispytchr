## Context

Actions are declared per source in the sources module (`DispatchPolicy.actions`), queued
by `CaptureRequest` by name in the capture transaction, then run by `RunPendingActions`
in the worker (ADR 0005). `RunPendingActions` loads the request and the contact, checks
the cooldown (`action.cooldown`), and calls the `ActionDispatcher` port with
`run(action, contact)`. The only implementation is `EmailActionExecutor`, wrapped by
`InstrumentedActionDispatcher`, which tags its span with `action.template`. `Action` is
an alias of `EmailAction`. The consent given through a request is stored as a
`ConsentProof` that holds its `request_id`.

## Goals / Non-Goals

**Goals:**

- Reuse the queue, retries, attempts and telemetry of the actions: a notification is
  one more action type, not a second mechanism.
- Keep Slack in one outbound adapter; the domain and the application talk about a team
  notification.
- Fail at start-up, not on a visitor's request, when a notification cannot be sent.

**Non-Goals:**

- A generic webhook action, or one adapter per chat tool.
- Formatting (Slack blocks, links, mentions): plain text only.

## Decisions

### D1. A notification is an action declared per source

`NotificationAction(name)` in `domain/model/action.py`, and `type Action = EmailAction
| NotificationAction`. It has no template, no parameters and no cooldown.

Alternatives:

- **A `CaptureObserver` that posts to Slack**: rejected. It runs inside the HTTP
  request (the visitor waits on Slack), has no retry and no recorded attempt.
- **One global setting that notifies for every source**: rejected. The sources module is
  where the operator already says what happens after a capture; a per-source action
  lets them notify only some sources.

### D2. Cooldown only for actions that have one

`EmailAction.cooldown` stays a required `timedelta`. `NotificationAction` exposes a
`cooldown` property that returns `None`, and `RunPendingActions._is_within_cooldown`
returns `False` when the action's cooldown is `None`, without reading the attempts.

Alternative: `isinstance(action, EmailAction)` in the use case. Rejected: the use case
would know the list of action types, and the next type would need a change there.

### D3. `ActionDispatcher.run(action, request, contact)`

The message needs the request's source and whether this request gave the newsletter
consent. `RunPendingActions` already loads the request; it passes it on.
`EmailActionExecutor` ignores it.

Alternative: put the source id and consent flag in the queued row. Rejected: a
migration for data the request already holds.

The flag comes from the domain: `Contact.consented_through(purpose, request_id) ->
bool`, true when the contact's active consent for `purpose` has a proof for that
request. Reading `payload["newsletter_consent"]` was rejected: the stored consent is the
fact, the payload is what the visitor sent.

### D4. One executor per action type, and a router

- `NotificationActionExecutor` (application service): `__init__(notifier: TeamNotifier
  | None, sources)` checks every `NotificationAction` of the sources and raises
  `InvalidSource` naming the source and the action when `notifier` is `None`. `run`
  builds `New request on <source id> (newsletter: yes|no)` and calls
  `notifier.notify(text)`; `NotificationNotSent` becomes `ActionFailed` with the same
  summary.
- `EmailActionExecutor` checks and runs only `EmailAction`s.
- `ActionRouter` (application service, implements `ActionDispatcher`): `match` on the
  action type, hands it to the matching executor. mypy checks the match is exhaustive
  (`assert_never`).

Alternative: one executor for every type. Rejected: two reasons to change in one class
(SRP), and the email checks would grow `if` branches per type.

### D5. Outbound port `TeamNotifier`

`application/ports/outbound/team_notifier.py`: `TeamNotifier.notify(text: str) ->
None`, raising `NotificationNotSent` whose message is a short summary safe to store.
Named after the need, not after Slack. A plain `str`: the message has one line and no
structure yet (YAGNI).

### D6. Slack adapter with the standard library

`adapters/outbound/slack/webhook_notifier.py`: `SlackWebhookNotifier(url, timeout)`
posts `{"text": text}` as JSON with `urllib.request`. Timeout of 10 seconds
(`NOTIFICATION_TIMEOUT_SECONDS`), like the SMTP default. Error summaries, never the URL:

- timeout → `notification timeout`;
- `HTTPError` → `notification refused: http <code>`;
- any other `OSError` (DNS, connection refused, TLS) → `notification unreachable`.

The URL is kept with `repr=False` semantics (not in `__repr__`), and the adapter logs
nothing itself: the worker already logs the failed try with the summary.

Alternatives: `httpx` or `slack_sdk`. Rejected: a new runtime dependency for one POST
(`httpx` is only a dev dependency today).

### D7. Setting and wiring

`Settings.slack_webhook_url: str = field(default="", repr=False)`, read from
`DISPYTCHR_SLACK_WEBHOOK_URL`. When set, it must parse with scheme `https` and a host,
or start-up fails with `DISPYTCHR_SLACK_WEBHOOK_URL must be an https URL` (the value is
not repeated). `bootstrap.py` builds `SlackWebhookNotifier` only when the URL is set,
passes it (or `None`) to `NotificationActionExecutor`, and wires `ActionRouter` inside
`InstrumentedActionDispatcher`. `_log_start` logs `team_notification: true/false`,
never the URL.

### D8. Telemetry

`InstrumentedActionDispatcher` sets `dispytchr.action.template` only for an
`EmailAction`. The action span, duration and attempt counters already cover the
notification (observability spec, unchanged). No span of its own for the Slack call:
one HTTP call inside the action span adds nothing.

No ADR: this adds an action type and an adapter within the design of ADR 0005.

## Risks / Trade-offs

- [Webhook URL leak] Anyone with the URL can post in the channel → it is a setting
  (never in the sources module), excluded from `repr`, never in a summary or a log; the
  tests check the summaries for each error kind.
- [Duplicate message] Delivery is at least once (ADR 0005): a worker that dies after
  the post and before recording it posts again → accepted, a duplicate line in a chat
  channel is harmless.
- [Slack rate limit] About one message per second per webhook → a `429` is a failed try,
  retried later; volumes are a few requests a day.
- [Revoked webhook] Every notification fails until the setting is fixed → each failure
  is a `failed` attempt with `notification refused: http 404`, visible in logs and
  metrics; the email actions are not affected.

## Migration Plan

Deploy, then set `DISPYTCHR_SLACK_WEBHOOK_URL` and add a `NotificationAction` to the
sources module (in that order: the reverse stops start-up). Rollback: remove the action
from the sources; queued notifications then finish as `failed` with `action no longer
declared`, as for any removed action.
