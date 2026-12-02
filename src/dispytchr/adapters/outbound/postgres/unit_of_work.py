from types import TracebackType
from typing import Self

from sqlalchemy import Connection, Engine, RootTransaction

from dispytchr.adapters.outbound.postgres.repositories import (
    SqlActionAttemptRepository,
    SqlContactRepository,
    SqlCustomerRequestRepository,
    SqlPendingActionRepository,
)


class SqlUnitOfWork:
    """One database transaction. Build a new instance per use case execution."""

    def __init__(self, engine: Engine) -> None:
        self._engine = engine
        self._connection: Connection | None = None
        self._transaction: RootTransaction | None = None
        self._contacts: SqlContactRepository | None = None
        self._requests: SqlCustomerRequestRepository | None = None
        self._attempts: SqlActionAttemptRepository | None = None
        self._pending_actions: SqlPendingActionRepository | None = None

    @property
    def contacts(self) -> SqlContactRepository:
        if self._contacts is None:
            raise RuntimeError("unit of work used outside of its `with` block")
        return self._contacts

    @property
    def requests(self) -> SqlCustomerRequestRepository:
        if self._requests is None:
            raise RuntimeError("unit of work used outside of its `with` block")
        return self._requests

    @property
    def attempts(self) -> SqlActionAttemptRepository:
        if self._attempts is None:
            raise RuntimeError("unit of work used outside of its `with` block")
        return self._attempts

    @property
    def pending_actions(self) -> SqlPendingActionRepository:
        if self._pending_actions is None:
            raise RuntimeError("unit of work used outside of its `with` block")
        return self._pending_actions

    def __enter__(self) -> Self:
        self._connection = self._engine.connect()
        self._transaction = self._connection.begin()
        self._contacts = SqlContactRepository(self._connection)
        self._requests = SqlCustomerRequestRepository(self._connection)
        self._attempts = SqlActionAttemptRepository(self._connection)
        self._pending_actions = SqlPendingActionRepository(self._connection)
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        try:
            if self._transaction is not None and self._transaction.is_active:
                self._transaction.rollback()
        finally:
            if self._connection is not None:
                self._connection.close()
            self._connection = self._transaction = None
            self._contacts = self._requests = None
            self._attempts = self._pending_actions = None

    def commit(self) -> None:
        if self._transaction is None:
            raise RuntimeError("unit of work used outside of its `with` block")
        self._transaction.commit()


class SqlUnitOfWorkFactory:
    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def __call__(self) -> SqlUnitOfWork:
        return SqlUnitOfWork(self._engine)
