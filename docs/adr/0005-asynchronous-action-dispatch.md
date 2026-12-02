# ADR 0005 — Asynchronous action dispatch with a PostgreSQL outbox and a worker

- **Status:** accepted
- **Date:** 2026-12-02

## Context

The actions of a request (an email today, calls to third-party services next) used to run
during the HTTP request. A slow provider made the visitor wait, a down provider answered
`503` for a request that was already stored, and nothing tried the action again. Each new
provider adds latency and one more way to fail. PostgreSQL is the only infrastructure
dispytchr needs, and it should stay that way for a single-tenant tool with a few requests
a day.

## Decision

- The capture writes one row per action into a `pending_actions` table, in the same
  transaction as the contact and the request (transactional outbox). The HTTP answer is
  `201` once that transaction commits.
- A separate process, `dispytchr-worker`, claims due rows with
  `SELECT ... FOR UPDATE SKIP LOCKED` and a lease, runs each action outside any
  transaction, then records the outcome (`action_attempts`) and deletes the row, or
  reschedules it with a growing delay (1 minute, doubling, at most 1 hour, 5 tries).
- The worker runs as a loop, or with `--once` to drain the queue from a scheduler.

## Alternatives

- **Background thread in the API process**: no new process, but a restart loses the
  work in progress, and serverless platforms may freeze the CPU between requests.
- **Message broker (RabbitMQ, Redis) or Celery**: new infrastructure to run and secure,
  and a broker cannot join the database transaction: a crash between the commit and the
  publish loses the action.
- **FastAPI `BackgroundTasks`**: runs after the answer, in the same process: lost on
  restart, no retries.

## Consequences

- No request is stored without its actions, and a provider outage only delays them.
- Delivery is at least once: a worker that dies after a send and before recording it
  makes the action run again once the lease expires.
- Whoever runs dispytchr must also run the worker; without it nothing is sent.
- The submission no longer reports action failures (**breaking**: no more `503`); they
  show in the recorded attempts, the logs and the metrics.
