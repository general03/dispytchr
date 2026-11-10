"""Request sources served by dispytchr.

Configuration as code: checked by mypy, validated by the value objects when this module
is imported, and by `InMemorySourceCatalog` (duplicate ids) when the catalog is built.
Imported only by `bootstrap.py`. Environment-specific origins come from
`DISPYTCHR_EXTRA_ALLOWED_ORIGINS`, not from here.
"""

from dispytchr.domain.model.identifiers import SourceId
from dispytchr.domain.model.source import RateLimit, Source, SourceKind

SOURCES: tuple[Source, ...] = (
    Source(
        id=SourceId("solid-ebook"),
        kind=SourceKind.PUBLIC,
        allowed_origins=("https://les-principes-solid-en-python.fr",),
        consent_wording_version="2026-11-v1",
        rate_limit=RateLimit(max_requests=5, window_seconds=600),
    ),
)
