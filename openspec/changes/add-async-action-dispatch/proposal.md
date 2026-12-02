## Why

Today the actions of a request (the email) run inside the HTTP request. A slow or down
provider makes the visitor wait up to the SMTP timeout, then shows an error (`503`) for a
request that is already stored, and nothing tries again. We are about to add actions
that call third-party services (a newsletter platform next), which makes this worse:
each new service adds latency and one more way to fail. Actions must run in the
background, with retries.

## What Changes

- The capture stores, in the same transaction, one **pending action** per action of the
  source (a PostgreSQL outbox). Nothing is sent during the HTTP request.
- A new **worker** process runs pending actions in the background: it picks the ones
  that are due, runs them, records the attempt, and retries a failed one later with a
  growing delay, up to a maximum number of tries.
- The cooldown per contact is checked when the worker runs the action, as today.
- `dispytchr-worker` command (loop, or `--once` to drain the queue and exit for a cron or
  a scheduled job); a `worker` service in `compose.yml`; `make worker` for local
  development.
- **BREAKING (HTTP contract)**: a stored submission always answers `201 Created`. The
  `503 Service Unavailable` for failed actions is removed: failures are now retried and
  visible in the recorded attempts, the logs and the metrics.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `action-dispatch`: actions are queued with the capture and run by a worker, failed
  tries are retried, the attempt is recorded once the action is finished.
- `request-capture`: the submission answers `201` as soon as the request is stored,
  whatever happens to its actions.
- `observability`: action and email spans come from the worker, not from the request
  trace; a failed try that will be retried is logged but not counted as an attempt; the
  `503` answer is no longer measured.

`action-dispatch` is still in the `add-action-dispatch` change: archive that change (and
`add-observability`) before this one, so the deltas apply to its spec.

## Impact

- **Layers**: domain (`PendingAction`, retry policy), application (`CaptureRequest` queues
  instead of running, new use case `RunPendingActions`), outbound PostgreSQL adapter
  (new table and repository, Alembic migration), new inbound adapter (the worker loop),
  new composition root entry point next to `asgi.py`, `compose.yml`, `Makefile`.
- **New ports**: inbound `RunPendingActions`; outbound `PendingActionRepository` (on the
  unit of work). `ActionDispatcher` is unchanged.
- **New dependencies**: none (`SELECT ... FOR UPDATE SKIP LOCKED` in PostgreSQL, stdlib
  for the loop and signals).
- **GDPR**: a pending action holds the request id, the action name, the number of tries,
  the next due time and the last error summary: no address, no message body. The worker
  reads the address from the contact when it runs. The pending action is deleted once
  the action is finished. No IP is involved.
- **Operations**: whoever runs dispytchr must also run the worker (a second process, or a
  scheduled `dispytchr-worker --once`). Without it, requests are stored but no email
  leaves. The email now leaves a few seconds after the submission instead of during it.
  Smoke tests that read the `503` to check the SMTP server must check the recorded
  attempt or the email instead.
- **Out of scope**: the newsletter action (next change), a command to replay actions
  that failed for good, a dashboard of the queue, a message broker.
