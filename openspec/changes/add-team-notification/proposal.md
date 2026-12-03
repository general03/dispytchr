## Why

The operator learns about a new request only by looking at the database or waiting for
the newsletter export. A short message in the team's chat channel right after each
request lets them see activity as it happens, without opening anything. Slack is the
first chat tool, through an incoming webhook.

## What Changes

- New action type `NotificationAction`, declared per source next to `EmailAction` in the
  sources module. Like the email action, it is queued with the request, run by the
  worker, retried on failure and recorded as an attempt.
- Its message names the source and says whether this request gave a newsletter consent,
  for example `New request on example-signup (newsletter: yes)`. It never holds the
  contact's email address nor any other field of the payload.
- No cooldown: every captured request is notified, a resubmission included.
- New outbound adapter that posts the message to a Slack incoming webhook (stdlib
  `urllib`), with a timeout.
- New setting `DISPYTCHR_SLACK_WEBHOOK_URL` (secret, `https` only). The application
  refuses to start when a source declares a notification action and the URL is not set.
- The `ActionDispatcher` port receives the request too, because the message needs the
  source and the consent given through this request.

## Capabilities

### New Capabilities

- `team-notification`: what the team notification says, where it goes, how it fails
  and is retried, and what it must never contain.

### Modified Capabilities

- `action-dispatch`: a source may declare a notification action next to its email
  actions; a notification action without a configured destination stops the
  application at start-up.

## Impact

- **Layers**: domain (new `NotificationAction`, `Action` becomes a union), application
  (outbound port `TeamNotifier`, application service that builds the message, a router
  that sends each action to its executor, `RunPendingActions` applies a cooldown only
  to actions that have one), outbound adapter `adapters/outbound/slack/`, telemetry
  wrapper (action type instead of template), `settings.py`, `bootstrap.py`.
- **New port**: outbound `TeamNotifier.notify(message)`, raising `NotificationNotSent`.
- **Changed port**: `ActionDispatcher.run(action, contact)` becomes
  `run(action, request, contact)`. Internal only: no HTTP contract change.
- **Storage**: none. Queued actions and attempts are stored by action name; no
  migration.
- **New dependencies**: none (stdlib `urllib.request` and `json`).
- **GDPR**: the message holds no personal data: the source id and a yes/no for the
  newsletter consent of this request, nothing that identifies the contact. Slack is
  therefore not a processor of contact data. The webhook URL is a secret: never logged,
  never in an error summary, never in a stored attempt. No IP is involved.
- **Operations**: the operator creates a Slack app with an incoming webhook for the
  channel, sets `DISPYTCHR_SLACK_WEBHOOK_URL`, and adds the action to their sources.
  The example source shipped with dispytchr is unchanged, so `make dev` needs no
  webhook.
- **Out of scope**: other chat tools (Teams, Discord, Mattermost), several channels or
  webhooks, notifying rejected submissions (403, 413, 422, 429), message templates per
  source, the contact's email or payload fields in the message, a digest of several
  requests.
