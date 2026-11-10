APP := src/dispytchr/asgi.py
HOST ?= 127.0.0.1
PORT ?= 8000
DB_CONTAINER ?= dispytchr-db
DB_PORT ?= 5432
DISPYTCHR_DATABASE_URL ?= postgresql+psycopg://dispytchr:dispytchr@localhost:$(DB_PORT)/dispytchr
export DISPYTCHR_DATABASE_URL

.DEFAULT_GOAL := help
.PHONY: help install lock dev run db-up db-down migrate test lint format typecheck check clean

help:
	@grep -E '^[a-z-]+:' $(MAKEFILE_LIST) | cut -d: -f1 | sort

install:
	uv sync
	uv run pre-commit install

lock:
	uv lock

dev:
	uv run fastapi dev $(APP) --host $(HOST) --port $(PORT)

run:
	uv run fastapi run $(APP) --host $(HOST) --port $(PORT)

db-up:
	docker run -d --name $(DB_CONTAINER) -p $(DB_PORT):5432 \
		-e POSTGRES_USER=dispytchr -e POSTGRES_PASSWORD=dispytchr -e POSTGRES_DB=dispytchr \
		postgres:17-alpine
	until docker exec $(DB_CONTAINER) pg_isready -U dispytchr -q; do sleep 1; done

db-down:
	docker rm -f $(DB_CONTAINER)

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
