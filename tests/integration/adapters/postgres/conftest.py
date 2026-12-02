from collections.abc import Iterator

import pytest
from sqlalchemy import Engine, text
from testcontainers.community.postgres import PostgresContainer

from dispytchr.adapters.outbound.postgres import SqlUnitOfWorkFactory, make_engine
from dispytchr.adapters.outbound.postgres.migrate import upgrade

POSTGRES_IMAGE = "postgres:17-alpine"


@pytest.fixture(scope="session")
def database_url() -> Iterator[str]:
    with PostgresContainer(POSTGRES_IMAGE, driver="psycopg") as container:
        url = container.get_connection_url()
        upgrade(url)
        yield url


@pytest.fixture(scope="session")
def session_engine(database_url: str) -> Iterator[Engine]:
    engine = make_engine(database_url)
    yield engine
    engine.dispose()


@pytest.fixture
def engine(session_engine: Engine) -> Engine:
    with session_engine.begin() as connection:
        connection.execute(
            text("TRUNCATE pending_actions, action_attempts, consents, customer_requests, contacts")
        )
    return session_engine


@pytest.fixture
def unit_of_work(engine: Engine) -> SqlUnitOfWorkFactory:
    return SqlUnitOfWorkFactory(engine)
