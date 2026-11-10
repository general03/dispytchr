import pytest

from dispytchr.domain.errors import DomainError, InvalidEmail
from dispytchr.domain.model.email import MAX_LENGTH, Email


def test_valid_address() -> None:
    assert Email.parse("alice@example.com").value == "alice@example.com"


def test_address_is_trimmed_and_lowercased() -> None:
    assert Email.parse("  Alice@Example.COM ") == Email("alice@example.com")


def test_str_is_the_value() -> None:
    assert str(Email.parse("bob@example.org")) == "bob@example.org"


def test_invalid_email_is_a_domain_error() -> None:
    assert issubclass(InvalidEmail, DomainError)


@pytest.mark.parametrize(
    "raw",
    [
        pytest.param("", id="empty"),
        pytest.param("alice.example.com", id="no-at"),
        pytest.param("alice@bob@example.com", id="two-ats"),
        pytest.param("@example.com", id="empty-local-part"),
        pytest.param("alice@localhost", id="domain-without-dot"),
        pytest.param("alice@example.", id="empty-domain-label"),
        pytest.param("alice@.example.com", id="leading-dot-domain"),
        pytest.param("ali ce@example.com", id="inner-whitespace"),
        pytest.param("alice@exa\tmple.com", id="inner-tab"),
    ],
)
def test_rejected_address(raw: str) -> None:
    with pytest.raises(InvalidEmail):
        Email.parse(raw)


def test_254_characters_is_accepted() -> None:
    domain = "@example.com"
    raw = "a" * (MAX_LENGTH - len(domain)) + domain

    assert len(Email.parse(raw).value) == MAX_LENGTH == 254


def test_255_characters_is_rejected() -> None:
    domain = "@example.com"
    raw = "a" * (MAX_LENGTH + 1 - len(domain)) + domain

    with pytest.raises(InvalidEmail, match="254"):
        Email.parse(raw)


def test_length_is_checked_after_trimming() -> None:
    domain = "@example.com"
    raw = "  " + "a" * (MAX_LENGTH - len(domain)) + domain + "  "

    assert len(Email.parse(raw).value) == MAX_LENGTH


def test_direct_construction_requires_normalized_value() -> None:
    with pytest.raises(InvalidEmail, match="normalized"):
        Email("Alice@example.com")
