import pytest

from dispytchr.adapters.outbound.in_memory.source_catalog import InMemorySourceCatalog
from dispytchr.application.ports.outbound.source_catalog import SourceCatalog
from dispytchr.domain.errors import InvalidSource, UnknownSource
from dispytchr.domain.model.identifiers import SourceId
from dispytchr.domain.model.source import Source, SourceKind
from tests.unit.fakes import EXAMPLE_ORIGIN, example_server_source, example_source


def other_source() -> Source:
    return Source(
        id=SourceId("event-2026"),
        kind=SourceKind.PUBLIC,
        allowed_origins=("https://event.example",),
        consent_wording_version="v1",
    )


def test_get_returns_the_declared_source() -> None:
    catalog: SourceCatalog = InMemorySourceCatalog([example_source(), other_source()])

    assert catalog.get("example-signup").id == SourceId("example-signup")
    assert [s.id.value for s in catalog.all()] == ["example-signup", "event-2026"]


@pytest.mark.parametrize("source_id", ["unknown", "Example-Signup", ""])
def test_unknown_source(source_id: str) -> None:
    catalog = InMemorySourceCatalog([example_source()])

    with pytest.raises(UnknownSource):
        catalog.get(source_id)


def test_catalog_checks_the_declared_sources_as_a_whole() -> None:
    with pytest.raises(InvalidSource, match="example-signup"):
        InMemorySourceCatalog([example_source(), other_source(), example_source()])


def test_extra_origins_are_added_to_every_public_source() -> None:
    catalog = InMemorySourceCatalog(
        [example_source(), other_source()], extra_allowed_origins=["http://localhost:8080"]
    )

    assert catalog.get("example-signup").allowed_origins == (
        EXAMPLE_ORIGIN,
        "http://localhost:8080",
    )
    assert catalog.get("event-2026").allows_origin("http://localhost:8080")


def test_invalid_extra_origin_is_rejected() -> None:
    with pytest.raises(InvalidSource):
        InMemorySourceCatalog([example_source()], extra_allowed_origins=["localhost:8080"])


def test_server_source_gets_no_extra_origin() -> None:
    catalog = InMemorySourceCatalog(
        [example_source(), example_server_source()],
        extra_allowed_origins=["http://localhost:8080"],
    )

    assert catalog.get("example-backend").allowed_origins == ()
