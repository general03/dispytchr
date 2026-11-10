import uuid
from datetime import UTC, datetime
from uuid import UUID

from dispytchr.domain.model.timestamp import Timestamp


class SystemClock:
    def now(self) -> Timestamp:
        return Timestamp(datetime.now(UTC))


class UuidV7Generator:
    def new_id(self) -> UUID:
        return uuid.uuid7()
