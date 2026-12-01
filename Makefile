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
.PHONY: help install lock dev run local logs clear-cooldown down migrate test lint format typecheck check clean

help:
	@grep -E '^[a-z-]+:' $(firstword $(MAKEFILE_LIST)) | cut -d: -f1 | sort -u

install:
	uv sync
	uv run pre-commit install

lock:
	uv lock

# `make dev` serves the example sources and sends emails to the local Mailpit (start it with
# `docker compose up -d --wait`, PostgreSQL included),
# unless DISPYTCHR_SOURCES_MODULE, DISPYTCHR_TEMPLATES_DIR and DISPYTCHR_SMTP_* are set.
# It also serves the API docs (/openapi.json, /docs, /redoc), off by default elsewhere.
dev: export DISPYTCHR_SMTP_HOST ?= localhost
dev: export DISPYTCHR_SMTP_PORT ?= $(MAIL_SMTP_PORT)
dev: export DISPYTCHR_SMTP_SECURITY ?= none
dev: export DISPYTCHR_SMTP_FROM ?= dispytchr dev <dev@localhost>
dev: export DISPYTCHR_SOURCES_MODULE ?= dispytchr.sources
dev: export DISPYTCHR_TEMPLATES_DIR ?= src/dispytchr/adapters/outbound/email/templates
dev: export DISPYTCHR_API_DOCS ?= true
# `--no-access-log`: the access log writes the client IP, which must never be logged.
dev:
	uv run uvicorn $(APP) --reload --reload-dir src --no-access-log --host $(HOST) --port $(PORT)

run:
	uv run uvicorn $(APP) --no-access-log --host $(HOST) --port $(PORT)

local:
	docker compose --profile app up --build --wait
	@echo "dispytchr: http://localhost:$(PORT), Mailpit: http://localhost:$(MAIL_UI_PORT)"
	docker compose logs -f app

logs:
	docker compose logs -f app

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
