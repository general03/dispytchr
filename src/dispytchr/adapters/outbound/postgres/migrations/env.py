import os

from alembic import context
from sqlalchemy import engine_from_config, pool

from dispytchr.adapters.outbound.postgres.tables import metadata

config = context.config
url = config.get_main_option("sqlalchemy.url") or os.environ.get("DISPYTCHR_DATABASE_URL")
if not url:
    raise RuntimeError("set DISPYTCHR_DATABASE_URL (postgresql+psycopg://...) to run migrations")


def run_offline() -> None:
    context.configure(url=url, target_metadata=metadata, literal_binds=True)
    with context.begin_transaction():
        context.run_migrations()


def run_online() -> None:
    connectable = engine_from_config(
        {"sqlalchemy.url": url}, prefix="sqlalchemy.", poolclass=pool.NullPool
    )
    with connectable.connect() as connection:
        context.configure(connection=connection, target_metadata=metadata)
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_offline()
else:
    run_online()
