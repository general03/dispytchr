from collections.abc import Sequence
from typing import Protocol

from dispytchr.domain.model.source import Source


class SourceCatalog(Protocol):
    def get(self, source_id: str) -> Source:
        """Return the declared source, or raise `UnknownSource` (also for malformed ids)."""
        ...

    def all(self) -> Sequence[Source]: ...
