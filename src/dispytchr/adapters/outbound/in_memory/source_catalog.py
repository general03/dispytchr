from collections import Counter
from collections.abc import Iterable, Sequence

from dispytchr.domain.errors import InvalidSource, UnknownSource
from dispytchr.domain.model.source import Source


class InMemorySourceCatalog:
    """Sources declared with the application (`dispytchr.sources`), held in memory."""

    def __init__(
        self, sources: Iterable[Source], extra_allowed_origins: Sequence[str] = ()
    ) -> None:
        declared = tuple(sources)
        duplicates = sorted(
            str(source_id)
            for source_id, count in Counter(s.id for s in declared).items()
            if count > 1
        )
        if duplicates:
            raise InvalidSource(f"duplicate source identifiers: {', '.join(duplicates)}")
        self._sources = {
            source.id.value: source.with_extra_origins(extra_allowed_origins) for source in declared
        }

    def get(self, source_id: str) -> Source:
        try:
            return self._sources[source_id]
        except KeyError:
            raise UnknownSource(source_id) from None

    def all(self) -> Sequence[Source]:
        return tuple(self._sources.values())
