APP := dispytchr.asgi:app
HOST ?= 127.0.0.1
PORT ?= 8000
DB_PORT ?= 5432
MAIL_SMTP_PORT ?= 1025
MAIL_UI_PORT ?= 8025
# Read by `compose.yml` for its published ports.
export PORT DB_PORT MAIL_SMTP_PORT MAIL_UI_PORT

# Your local settings, in `.env` (git-ignored): one `NAME=value` per line, without quotes.
# Make reads the file itself: write `$` as `$$`, and `#` starts a comment.
# They win over the shell environment; `make dev NAME=value` wins over them.
ENV_FILE ?= .env
-include $(ENV_FILE)
export $(shell sed -n 's/^\([A-Za-z_][A-Za-z0-9_]*\)[[:space:]]*=.*/\1/p' $(ENV_FILE) 2>/dev/null)

DISPYTCHR_DATABASE_URL ?= postgresql+psycopg://dispytchr:dispytchr@localhost:$(DB_PORT)/dispytchr
export DISPYTCHR_DATABASE_URL

.DEFAULT_GOAL := help
.PHONY: help install lock dev worker export-newsletter run local logs request clear-cooldown down migrate test lint format typecheck check clean

help:
	@grep -E '^[a-z-]+:' $(firstword $(MAKEFILE_LIST)) | cut -d: -f1 | sort -u

install:
	uv sync
	uv run pre-commit install

lock:
	uv lock

# `make dev` serves the example sources, and `make worker` and `make export-newsletter`
# send their emails to the local Mailpit (start it with `docker compose up -d --wait`,
# PostgreSQL included), unless DISPYTCHR_SOURCES_MODULE, DISPYTCHR_TEMPLATES_DIR and
# DISPYTCHR_SMTP_* are set.
dev worker export-newsletter: export DISPYTCHR_SMTP_HOST ?= localhost
dev worker export-newsletter: export DISPYTCHR_SMTP_PORT ?= $(MAIL_SMTP_PORT)
dev worker export-newsletter: export DISPYTCHR_SMTP_SECURITY ?= none
dev worker export-newsletter: export DISPYTCHR_SMTP_FROM ?= dispytchr dev <dev@localhost>
dev worker export-newsletter: export DISPYTCHR_SOURCES_MODULE ?= dispytchr.sources
dev worker export-newsletter: export DISPYTCHR_TEMPLATES_DIR ?= src/dispytchr/adapters/outbound/email/templates
dev: export DISPYTCHR_API_DOCS ?= true
# `--no-access-log`: the access log writes the client IP, which must never be logged.
dev:
	uv run uvicorn $(APP) --reload --reload-dir src --no-access-log --host $(HOST) --port $(PORT)

# Runs the queued actions; `make worker ONCE=true` runs the due ones, then exits.
worker:
	uv run dispytchr-worker $(if $(filter true,$(ONCE)),--once)

# Lists the contacts with a newsletter consent as CSV, or emails the file with SEND_TO.
# `@`: make does not echo the command into the CSV.
export-newsletter:
	@uv run dispytchr-export-newsletter $(if $(SINCE),--since "$(SINCE)") $(if $(LAST_DAYS),--last-days "$(LAST_DAYS)") $(if $(SEND_TO),--send-to "$(SEND_TO)")

run:
	uv run uvicorn $(APP) --no-access-log --host $(HOST) --port $(PORT)

local:
	docker compose --profile app up --build --wait
	@echo "dispytchr: http://localhost:$(PORT), Mailpit: http://localhost:$(MAIL_UI_PORT)"
	docker compose logs -f app worker

logs:
	docker compose logs -f app worker

request:
	scripts/send-request.sh $(if $(filter true,$(PROD)),--prod) $(if $(filter true,$(CONSENT)),--consent) $(if $(EMAIL),"$(EMAIL)")

clear-cooldown:
	scripts/clear-cooldown.sh $(if $(EMAIL),"$(EMAIL)")

down:
	docker compose --profile app down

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
