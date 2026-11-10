# ADR 0001 — Hexagonal architecture

- **Status:** accepted
- **Date:** 2026-11-09

## Context

dispytchr receives customer requests from several kinds of sources (web forms, event
platforms, webhooks...), stores the contact in a knowledge base and dispatches follow-up
actions (email, CRM...). Sources and actions will keep being added; each one is a
different technology. The business rules (email normalization, one contact per email,
provable consent) must not change when a source or an action is added, and must be
testable without a web server or a database.

## Decision

Use a hexagonal architecture (ports & adapters):

- `domain`: entities, value objects, business rules, domain errors. Standard library
  only, no I/O (time, randomness and identifiers are ports too).
- `application`: use cases, inbound ports (what the application offers) and outbound
  ports (what it needs), all as `typing.Protocol`, named after the need.
- `adapters.inbound`: one adapter per kind of stimulus (HTTP first); each request source
  is an inbound adapter concern.
- `adapters.outbound`: one adapter per technology (storage, each action).
- `bootstrap.py`: the only composition root, wiring adapters to ports by constructor
  injection.

Dependencies point inwards. The rule is enforced by
`tests/architecture/test_dependency_rule.py`, which statically analyses imports.

## Consequences

- Adding a source or an action means writing an adapter, without touching the domain.
- The domain and use cases are tested with in-memory fakes; adapters with integration
  tests against real infrastructure.
- More files and indirection than a framework-centric layout; accepted for the
  testability and replaceability it buys.
- Third-party libraries (FastAPI, Pydantic, SQLAlchemy...) may only be imported by
  adapters and the composition root.
