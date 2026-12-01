# syntax=docker/dockerfile:1
FROM ghcr.io/astral-sh/uv:0.13.7 AS uv

FROM python:3.14-slim AS build
COPY --from=uv /uv /bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
WORKDIR /app

COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --no-install-project
COPY README.md LICENSE ./
COPY src ./src

RUN chmod -R a+rX src && uv sync --locked --no-dev

FROM python:3.14-slim
RUN useradd --system --no-create-home --uid 10001 dispytchr
WORKDIR /app
COPY --from=build /app/.venv ./.venv
COPY --from=build /app/src ./src
COPY alembic.ini ./
ENV PATH=/app/.venv/bin:$PATH PYTHONUNBUFFERED=1
USER dispytchr
EXPOSE 8000

CMD ["uvicorn", "dispytchr.asgi:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]
