APP := dispytchr.asgi:app
HOST ?= 127.0.0.1
PORT ?= 8000
DB_CONTAINER ?= dispytchr-db
DB_PORT ?= 5432
MAIL_CONTAINER ?= dispytchr-mail
MAIL_SMTP_PORT ?= 1025
MAIL_UI_PORT ?= 8025
DISPYTCHR_DATABASE_URL ?= postgresql+psycopg://dispytchr:dispytchr@localhost:$(DB_PORT)/dispytchr
export DISPYTCHR_DATABASE_URL

.DEFAULT_GOAL := help
.PHONY: help install lock dev run db-up db-down mail-up mail-down migrate test lint format typecheck check clean

help:
	@grep -E '^[a-z-]+:' $(MAKEFILE_LIST) | cut -d: -f1 | sort -u

install:
	uv sync
	uv run pre-commit install

lock:
	uv lock

# `make dev` serves the example sources and sends emails to the local Mailpit (`make mail-up`),
# unless DISPYTCHR_SOURCES_MODULE, DISPYTCHR_TEMPLATES_DIR and DISPYTCHR_SMTP_* are set.
dev: export DISPYTCHR_SMTP_HOST ?= localhost
dev: export DISPYTCHR_SMTP_PORT ?= $(MAIL_SMTP_PORT)
dev: export DISPYTCHR_SMTP_SECURITY ?= none
dev: export DISPYTCHR_SMTP_FROM ?= dispytchr dev <dev@localhost>
dev: export DISPYTCHR_SOURCES_MODULE ?= dispytchr.sources
dev: export DISPYTCHR_TEMPLATES_DIR ?= src/dispytchr/adapters/outbound/email/templates
# `--no-access-log`: the access log writes the client IP, which must never be logged.
dev:
	uv run uvicorn $(APP) --reload --reload-dir src --no-access-log --host $(HOST) --port $(PORT)

run:
	uv run uvicorn $(APP) --no-access-log --host $(HOST) --port $(PORT)

db-up:
	docker run -d --name $(DB_CONTAINER) -p $(DB_PORT):5432 \
		-e POSTGRES_USER=dispytchr -e POSTGRES_PASSWORD=dispytchr -e POSTGRES_DB=dispytchr \
		postgres:17-alpine
	until docker exec $(DB_CONTAINER) pg_isready -U dispytchr -q; do sleep 1; done

db-down:
	docker rm -f $(DB_CONTAINER)

mail-up:
	docker run -d --name $(MAIL_CONTAINER) -p $(MAIL_SMTP_PORT):1025 -p $(MAIL_UI_PORT):8025 \
		axllent/mailpit:v1.27
	@echo "Mailpit: http://localhost:$(MAIL_UI_PORT)"

mail-down:
	docker rm -f $(MAIL_CONTAINER)

migrate:
	uv run alembic upgrade head

test:
	uv run pytest --cov

lint:
	uv run ruff check .
	uv run ruff format --check .

format:
	uv run ruff check --fix .
	uv run ruff format .

typecheck:
	uv run mypy

check: lint typecheck test

clean:
	rm -rf .pytest_cache .mypy_cache .ruff_cache .coverage htmlcov coverage.xml dist build
	find . -type d -name __pycache__ -prune -exec rm -rf {} +
