## Context

`CaptureRequest` stores the capture, then runs each action of the source during the HTTP
request (`ActionDispatcher.run`), records an `ActionAttempt` per action, and the router
answers `503` if one failed. Nothing retries a failed action: only a resubmission by the
visitor does. The next change adds a newsletter action that calls a third-party HTTP
service, so actions need to leave the HTTP request and be retried.

Constraints: use cases are synchronous; the domain is stdlib-only; PostgreSQL is already
the only infrastructure; the API runs as a single process (in-memory rate limiter);
production may be a serverless container.

## Goals / Non-Goals

**Goals:**

- No action runs during the HTTP request; the visitor gets `201` as soon as the capture
  is stored.
- A request is never stored without its actions (no lost email when the process stops
  between the commit and the send).
- A failed try is retried with a growing delay, a bounded number of times.
- No new infrastructure: PostgreSQL holds the queue.

**Non-Goals:**

- Exactly-once delivery: an action can run twice if a worker dies after the send and
  before recording it (see Risks).
- A command or a page to replay actions that failed for good.
- Priorities, per-action retry settings, a dead-letter table.

## Decisions

### D1. A PostgreSQL outbox, not a broker or a thread

The capture writes one row per action into a `pending_actions` table in the same unit of
work as the contact and the request. A worker reads that table.

Alternatives:

- **Background thread in the API process**: no new process, but the queue would be lost
  on restart (or still need a table), and a serverless platform may freeze the CPU
  between requests.
- **Message broker (RabbitMQ, Redis) or Celery**: a new piece of infrastructure to run
  and secure for a few messages per day, and a broker cannot join the database
  transaction, so a crash between the commit and the publish loses the action.
- **FastAPI `BackgroundTasks`**: runs after the answer, in the same process: same loss on
  restart, no retries.

This is a significant decision: it becomes ADR 0005.

### D2. A separate `pending_actions` table; `action_attempts` stays the final record

`pending_actions`: `request_id`, `action_name` (primary key together, like
`action_attempts`), `position` (order declared by the source), `tries`, `due_at`,
`locked_until`, `last_error`. The row is deleted when the action is finished, in the same
transaction that adds the `ActionAttempt`.

Alternative: add a `pending` outcome and retry columns to `action_attempts`. Rejected: it
mixes a work queue with a history, and every query on attempts (the cooldown) would have
to filter out pending rows.

### D3. Claiming with a lease and `SKIP LOCKED`

The worker claims one due row at a time in a short transaction:

```
SELECT ... FROM pending_actions
WHERE due_at <= now AND (locked_until IS NULL OR locked_until < now)
ORDER BY due_at, position LIMIT 1 FOR UPDATE SKIP LOCKED;
UPDATE pending_actions SET locked_until = now + LEASE WHERE <that row>;
```

It commits, then runs the action outside any transaction (as today, a slow SMTP server
must not hold a database connection), then records the result in a new unit of work.
The lease (5 minutes, longer than any provider timeout) frees the row if the worker dies.
`SKIP LOCKED` lets several workers run without trying the same action twice at once.

Alternative: keep a transaction open with `FOR UPDATE` during the send. Rejected: holds a
connection and a lock for the whole network call.

### D4. Retry policy in the domain

`RetryPolicy` (domain value object): 5 tries at most; delay `1 min * 2^(tries - 1)`,
capped at 1 hour (1, 2, 4, 8 minutes). Fixed in code: no setting until someone needs a
different one (YAGNI). The `PendingAction` entity decides: `record_failure(error, now)`
returns either the next due time or "finished as failed".

### D5. The worker is an inbound adapter with its own entry point

- Inbound port `RunPendingActionsPort` (`run_next() -> bool`: tries the next due action,
  `False` when none is due), implemented by the `RunPendingActions` use case that claims, checks the cooldown, calls
  `ActionDispatcher`, and records the outcome. The cooldown and observer logic now
  living in `CaptureRequest` moves there.
- `adapters/inbound/worker/loop.py`: the loop (poll every 2 seconds when idle, at once
  while actions are due), signal handling (`SIGTERM`/`SIGINT` stop after the
  current action), and the `--once` mode. No business rule.
- `worker.py`, next to `asgi.py`, is the composition root of the process: it calls
  `bootstrap`, which builds the same adapters as for the API, once the command line is
  read (so `--help` needs no configuration). Script
  `dispytchr-worker` in `pyproject.toml`.

Alternative: a CLI command inside the API process. Rejected: the API and the worker scale
and restart separately.

### D6. `CaptureRequest` only queues

`CaptureRequest` adds one `PendingAction` per action of the source (due now, in declared
order) in the capture's unit of work, and returns the request id. `CaptureResult.any_failed`,
`SubmissionFailed`, `SubmissionFailedResponse` and the `503` route answer are removed.
`CaptureObserver.request_captured` is unchanged; `action_attempted` is now called by the
worker, plus a log line per failed try.

### D7. Running the worker

- `compose.yml`: a `worker` service (profile `app`, same image, command
  `dispytchr-worker`), after `migrate`.
- `make worker`: runs the worker locally with the same settings as `make dev`.
- Production is the operator's choice: a second long-running process, or a scheduler
  that starts `dispytchr-worker --once` every minute. The README documents both, and
  that nothing is sent without a worker.

## Risks / Trade-offs

- [At-least-once] A worker that dies after the send and before recording it leaves the
  row locked; after the lease, the action runs again → the visitor may get the email
  twice. Mitigation: the window is small (one network call); a later success recorded by
  another request still triggers the cooldown.
- [No worker running] Requests are stored but nothing is sent, silently. Mitigation:
  documented; the worker logs a start line and each run; the `request captured` /
  `action attempted` gap shows in the logs and metrics.
- [Delay] The email leaves within a few seconds instead of during the request (or within
  a minute with a scheduled `--once`). Acceptable for an email.
- [Breaking contract] Pages that showed an error on `503` never see it again. Recorded as
  **Breaking** in the CHANGELOG.
- [Cooldown race] Two requests from the same contact, queued together, can both pass the
  cooldown check if two workers run them at the same time. Accepted: rare, and the
  cooldown is a protection against floods, not a strict rule.

## Migration Plan

1. Alembic migration: create `pending_actions`. Existing requests are not queued again
   (their attempts are already recorded).
2. Deploy the API and the worker together; the API no longer runs actions.
3. Rollback: redeploy the previous version; rows left in `pending_actions` are ignored by
   it and can be dropped with the table by the downgrade migration.
