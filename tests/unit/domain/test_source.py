import pytest

from dispytchr.domain.errors import DomainError, InvalidSource, UnknownSource
from dispytchr.domain.model.identifiers import SourceId
from dispytchr.domain.model.source import DEFAULT_RATE_LIMIT, RateLimit, Source, SourceKind

ORIGIN = "https://les-principes-solid-en-python.fr"


def source(**overrides: object) -> Source:
    fields: dict[str, object] = {
        "id": SourceId("solid-ebook"),
        "kind": SourceKind.PUBLIC,
        "allowed_origins": (ORIGIN,),
        "consent_wording_version": "2026-11-v1",
    }
    return Source(**(fields | overrides))  # type: ignore[arg-type]


def test_source_defaults_to_5_requests_per_10_minutes() -> None:
    assert source().rate_limit == DEFAULT_RATE_LIMIT == RateLimit(5, 600)


def test_allows_only_declared_origins() -> None:
    declared = source()

    assert declared.allows_origin(ORIGIN)
    assert not declared.allows_origin("https://evil.example")
    assert not declared.allows_origin(None)


def test_extra_origins_are_merged_without_duplicates() -> None:
    extended = source().with_extra_origins(["http://localhost:8080", ORIGIN])

    assert extended.allowed_origins == (ORIGIN, "http://localhost:8080")
    assert extended.allows_origin("http://localhost:8080")


@pytest.mark.parametrize(
    "overrides",
    [
        pytest.param({"consent_wording_version": ""}, id="empty-wording-version"),
        pytest.param({"allowed_origins": ()}, id="public-without-origin"),
        pytest.param({"allowed_origins": ("les-principes.fr",)}, id="origin-without-scheme"),
        pytest.param({"allowed_origins": (ORIGIN + "/",)}, id="origin-with-trailing-slash"),
    ],
)
def test_invalid_source_is_rejected(overrides: dict[str, object]) -> None:
    with pytest.raises(InvalidSource):
        source(**overrides)


@pytest.mark.parametrize(("max_requests", "window_seconds"), [(0, 600), (5, 0), (-1, -1)])
def test_invalid_rate_limit_is_rejected(max_requests: int, window_seconds: int) -> None:
    with pytest.raises(InvalidSource):
        RateLimit(max_requests, window_seconds)


def test_unknown_source_is_a_domain_error_naming_the_source() -> None:
    error = UnknownSource("nope")

    assert isinstance(error, DomainError)
    assert error.source_id == "nope"
    assert "'nope'" in str(error)
