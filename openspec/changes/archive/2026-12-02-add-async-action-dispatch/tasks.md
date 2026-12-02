## 1. Prerequisites and decision

- [x] 1.1 Archive `add-action-dispatch` and `add-observability` so `action-dispatch` exists in `openspec/specs/`
- [x] 1.2 ADR 0005 "Asynchronous action dispatch with a PostgreSQL outbox and a worker" (D1, alternatives), linked from README and docs/architecture.md

## 2. Domain

- [x] 2.1 `RetryPolicy` (5 tries, 1 min doubling, capped at 1 hour) with unit tests for each delay and the last try
- [x] 2.2 `PendingAction` (request id, action name, position, tries, due_at, last_error) with `PendingAction.queue(...)` and `record_failure(error, now)` returning the next due time or "failed for good" (unit tests)

## 3. Application

- [x] 3.1 Outbound port `PendingActionRepository` on `UnitOfWork` (`add`, `claim_due(now, lease)`, one action at a time, `reschedule`, `remove`); fake in `tests/unit/fakes.py` that reproduces the lease and the ordering
- [x] 3.2 `CaptureRequest` queues one `PendingAction` per action in the capture's unit of work and no longer runs actions; remove `CaptureResult.any_failed` (unit tests: actions queued in order, nothing queued when storage fails, nothing dispatched during capture)
- [x] 3.3 Inbound port `RunPendingActions` and use case: claim due actions, skip within the cooldown, run through `ActionDispatcher`, record the attempt and remove the row when finished, reschedule on failure, call `CaptureObserver.action_attempted` and log failed tries (unit tests: success, skipped, failure then retry, last try failed, cooldown on retry, next action still tried after a failure)
- [x] 3.4 Expose `run_pending_actions` on `UseCases`

## 4. Outbound adapters

- [x] 4.1 Table `pending_actions` in `tables.py` and its Alembic migration (upgrade and downgrade); migration test still matches `tables.py`
- [x] 4.2 `SqlPendingActionRepository` with `FOR UPDATE SKIP LOCKED` and the lease (integration tests: claim order, due time, lease expiry, two concurrent claims never return the same row)

## 5. Inbound adapters

- [x] 5.1 Worker loop in `adapters/inbound/worker/` (poll interval, `--once`, stop on `SIGTERM`/`SIGINT` after the current action) with unit tests on a fake use case
- [x] 5.2 HTTP: remove `SubmissionFailed`, `SubmissionFailedResponse` and the 503 answer of the route; integration tests for the modified `request-capture` scenarios (201 when the SMTP server is down, 201 within the cooldown)
- [x] 5.3 Architecture test: the worker adapter follows the dependency rule like the HTTP adapter

## 6. Wiring and running

- [x] 6.1 `worker.py` entry point using `bootstrap`, `dispytchr-worker` script in `pyproject.toml`; start-up log line
- [x] 6.2 `worker` service in `compose.yml` (profile `app`, after `migrate`) and `make worker`
- [x] 6.3 End-to-end check: `make local`, `make request`, email in Mailpit sent by the worker; SMTP stopped then restarted, email sent on retry

## 7. Documentation

- [x] 7.1 README (worker, how to run it in production, `make worker`), docs/architecture.md (capture flow, worker flow, persistence), CHANGELOG `[Unreleased]` with **Breaking** for the removed 503
- [x] 7.2 `make check` green
