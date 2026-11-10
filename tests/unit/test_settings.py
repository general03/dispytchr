from ipaddress import ip_network

import pytest

from dispytchr.settings import Settings

DATABASE_URL = "postgresql+psycopg://u:p@db:5432/d"


def test_settings_defaults() -> None:
    assert Settings.from_env({"DISPYTCHR_DATABASE_URL": DATABASE_URL}) == Settings(
        database_url=DATABASE_URL
    )


def test_settings_require_the_database_url() -> None:
    with pytest.raises(RuntimeError, match="DISPYTCHR_DATABASE_URL"):
        Settings.from_env({})


def test_settings_from_environment() -> None:
    settings = Settings.from_env(
        {
            "DISPYTCHR_DATABASE_URL": DATABASE_URL,
            "DISPYTCHR_EXTRA_ALLOWED_ORIGINS": "http://localhost:8080, http://127.0.0.1:8080",
            "DISPYTCHR_TRUSTED_PROXIES": "127.0.0.1,10.0.0.0/8",
        }
    )

    assert settings.database_url == DATABASE_URL
    assert settings.extra_allowed_origins == ("http://localhost:8080", "http://127.0.0.1:8080")
    assert settings.trusted_proxies == (ip_network("127.0.0.1"), ip_network("10.0.0.0/8"))


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("", ()),
        ("127.0.0.1", (ip_network("127.0.0.1/32"),)),
        (" 10.0.0.0/8 , ::1 ", (ip_network("10.0.0.0/8"), ip_network("::1/128"))),
    ],
)
def test_trusted_proxies_accept_addresses_and_networks(
    raw: str, expected: tuple[object, ...]
) -> None:
    settings = Settings.from_env(
        {"DISPYTCHR_DATABASE_URL": DATABASE_URL, "DISPYTCHR_TRUSTED_PROXIES": raw}
    )

    assert settings.trusted_proxies == expected
