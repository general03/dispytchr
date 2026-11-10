from ipaddress import ip_network

import dispytchr
from dispytchr.application.use_cases import UseCases
from dispytchr.bootstrap import Application, bootstrap
from dispytchr.domain.errors import DomainError
from dispytchr.settings import Settings

DATABASE_URL = "postgresql+psycopg://u:p@db:5432/d"


def test_version_is_exposed() -> None:
    assert isinstance(dispytchr.__version__, str)
    assert dispytchr.__version__


def test_bootstrap_builds_use_cases() -> None:
    application = bootstrap(Settings(database_url=DATABASE_URL))

    assert isinstance(application, Application)
    assert isinstance(application.use_cases, UseCases)
    assert application.sources.get("solid-ebook")


def test_domain_error_is_an_exception() -> None:
    assert issubclass(DomainError, Exception)


def test_extra_origins_reach_the_catalog_and_http_settings() -> None:
    application = bootstrap(
        Settings(
            database_url=DATABASE_URL,
            extra_allowed_origins=("http://localhost:8080",),
            trusted_proxies=(ip_network("127.0.0.1"),),
        )
    )

    assert application.sources.get("solid-ebook").allows_origin("http://localhost:8080")
    assert application.http.trusted_proxies == (ip_network("127.0.0.1"),)
