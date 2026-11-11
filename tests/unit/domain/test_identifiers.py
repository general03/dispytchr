from uuid import UUID

import pytest

from dispytchr.domain.errors import InvalidIdentifier
from dispytchr.domain.model.identifiers import ConsentId, ContactId, RequestId, SourceId

SOME_UUID = UUID("01920000-0000-7000-8000-000000000001")


@pytest.mark.parametrize("id_type", [ContactId, RequestId, ConsentId])
def test_uuid_identifiers_compare_by_value(id_type: type[ContactId]) -> None:
    assert id_type(SOME_UUID) == id_type(SOME_UUID)
    assert str(id_type(SOME_UUID)) == str(SOME_UUID)


def test_identifiers_of_different_kinds_are_not_equal() -> None:
    assert ContactId(SOME_UUID) != RequestId(SOME_UUID)  # type: ignore[comparison-overlap]


@pytest.mark.parametrize("value", ["example-signup", "a", "event-2026", "42"])
def test_valid_source_id(value: str) -> None:
    assert str(SourceId(value)) == value


@pytest.mark.parametrize(
    "value", ["", "Example-Signup", "example_signup", "example signup", "example/signup"]
)
def test_invalid_source_id_names_the_identifier(value: str) -> None:
    with pytest.raises(InvalidIdentifier) as excinfo:
        SourceId(value)

    assert repr(value) in str(excinfo.value)
