# ADR 0003 — PostgreSQL with SQLAlchemy Core, psycopg 3 and Alembic

- **Status:** accepted
- **Date:** 2026-11-09

## Context

dispytchr stores contacts, their requests and their consents in its own knowledge base.
The data is relational (a contact has many requests and consents, consents reference
requests), consent must be provable, and a capture must be atomic. The domain model is
made of plain dataclasses that must not carry persistence metadata (ADR 0001).

## Decision

- **PostgreSQL** as the database: transactions, constraints (`UNIQUE` email), `JSONB`
  for the submitted payload.
- **SQLAlchemy Core** (not the ORM) in `adapters/outbound/postgres`: tables are declared
  with `sqlalchemy.Table`, and repositories map domain objects to rows explicitly.
- **psycopg 3** (`psycopg[binary]`) as the driver.
- **Alembic** for schema migrations, run with `alembic upgrade head` at deploy time.
- The `UnitOfWork` port wraps one transaction and exposes the repositories; the SQL
  adapter commits on `commit()` and rolls back otherwise.
- Integration tests run against a real PostgreSQL started with testcontainers, marked
  `integration`.

## Alternatives

- **Raw psycopg**: no dependency on SQLAlchemy, but more boilerplate for queries and no
  migration tooling.
- **SQLAlchemy ORM with imperative mapping**: keeps classes free of base classes, but
  instruments them at runtime, brings implicit lazy loading and a heavier mental model
  for a handful of tables.

## Consequences

- Mapping code is explicit and a bit verbose, but domain classes stay untouched.
- Integration tests need Docker.
- Adding a table means a migration and the matching mapping code.
