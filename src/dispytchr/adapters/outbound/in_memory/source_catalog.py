from collections.abc import Iterable, Sequence

from dispytchr.domain.errors import UnknownSource
from dispytchr.domain.model.source import DeclaredSources, Source


class InMemorySourceCatalog:
    """The sources of the sources module, held in memory."""

    def __init__(
        self, sources: Iterable[Source], extra_allowed_origins: Sequence[str] = ()
    ) -> None:
        declared = DeclaredSources(tuple(sources))
        self._sources = {
            source.id.value: source.with_extra_origins(extra_allowed_origins)
            for source in declared.sources
        }

    def get(self, source_id: str) -> Source:
        try:
            return self._sources[source_id]
        except KeyError:
            raise UnknownSource(source_id) from None

    def all(self) -> Sequence[Source]:
        return tuple(self._sources.values())
