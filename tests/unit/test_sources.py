from dispytchr.adapters.outbound.in_memory.source_catalog import InMemorySourceCatalog
from dispytchr.domain.model.source import SourceKind
from dispytchr.sources import SOURCES


def test_catalog_builds_from_declared_sources() -> None:
    catalog = InMemorySourceCatalog(SOURCES)

    assert len(catalog.all()) == len(SOURCES)


def test_solid_ebook_is_a_public_source_of_the_landing_page() -> None:
    source = InMemorySourceCatalog(SOURCES).get("solid-ebook")

    assert source.kind is SourceKind.PUBLIC
    assert source.allowed_origins == ("https://les-principes-solid-en-python.fr",)
    assert source.consent_wording_version
    assert (source.rate_limit.max_requests, source.rate_limit.window_seconds) == (5, 600)
