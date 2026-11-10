import pytest

from dispytchr.adapters.outbound.in_memory.source_catalog import InMemorySourceCatalog
from dispytchr.application.ports.outbound.source_catalog import SourceCatalog
from dispytchr.domain.errors import InvalidSource, UnknownSource
from dispytchr.domain.model.identifiers import SourceId
from dispytchr.domain.model.source import Source, SourceKind
from tests.unit.fakes import SOLID_EBOOK_ORIGIN, solid_ebook_source


def other_source() -> Source:
    return Source(
        id=SourceId("event-2026"),
        kind=SourceKind.PUBLIC,
        allowed_origins=("https://event.example",),
        consent_wording_version="v1",
    )


def test_get_returns_the_declared_source() -> None:
    catalog: SourceCatalog = InMemorySourceCatalog([solid_ebook_source(), other_source()])

    assert catalog.get("solid-ebook").id == SourceId("solid-ebook")
    assert [s.id.value for s in catalog.all()] == ["solid-ebook", "event-2026"]


@pytest.mark.parametrize("source_id", ["unknown", "Solid-Ebook", ""])
def test_unknown_source(source_id: str) -> None:
    catalog = InMemorySourceCatalog([solid_ebook_source()])

    with pytest.raises(UnknownSource):
        catalog.get(source_id)


def test_duplicate_ids_are_rejected_and_named() -> None:
    with pytest.raises(InvalidSource, match="solid-ebook"):
        InMemorySourceCatalog([solid_ebook_source(), other_source(), solid_ebook_source()])


def test_extra_origins_are_added_to_every_public_source() -> None:
    catalog = InMemorySourceCatalog(
        [solid_ebook_source(), other_source()], extra_allowed_origins=["http://localhost:8080"]
    )

    assert catalog.get("solid-ebook").allowed_origins == (
        SOLID_EBOOK_ORIGIN,
        "http://localhost:8080",
    )
    assert catalog.get("event-2026").allows_origin("http://localhost:8080")


def test_invalid_extra_origin_is_rejected() -> None:
    with pytest.raises(InvalidSource):
        InMemorySourceCatalog([solid_ebook_source()], extra_allowed_origins=["localhost:8080"])
