import dataclasses
import logging
import sys
from collections.abc import Iterator
from ipaddress import ip_network
from pathlib import Path

import pytest

import dispytchr
from dispytchr.adapters.outbound.email.templates import EXAMPLE_TEMPLATES_DIR
from dispytchr.adapters.outbound.telemetry.setup import Telemetry
from dispytchr.application.use_cases import UseCases
from dispytchr.bootstrap import Application, bootstrap
from dispytchr.domain.errors import DomainError, InvalidSource
from dispytchr.settings import Settings, SmtpSettings
from tests.unit.in_memory_telemetry import InMemoryTelemetry

DATABASE_URL = "postgresql+psycopg://u:p@db:5432/d"
SMTP = SmtpSettings(host="localhost", sender="hello@sender.example")
EXAMPLE_SOURCES = "dispytchr.sources"


def test_version_is_exposed() -> None:
    assert isinstance(dispytchr.__version__, str)
    assert dispytchr.__version__


def test_bootstrap_builds_use_cases() -> None:
    application = bootstrap(
        Settings(
            database_url=DATABASE_URL,
            smtp=SMTP,
            sources_module=EXAMPLE_SOURCES,
            templates_dir=str(EXAMPLE_TEMPLATES_DIR),
        )
    )

    assert isinstance(application, Application)
    assert isinstance(application.use_cases, UseCases)
    assert application.sources.get("example-signup")


@pytest.fixture
def dispytchr_logger() -> logging.Logger:
    return logging.getLogger("dispytchr")


def example_settings(telemetry_export: bool = False) -> Settings:
    return Settings(
        database_url=DATABASE_URL,
        smtp=SMTP,
        sources_module=EXAMPLE_SOURCES,
        templates_dir=str(EXAMPLE_TEMPLATES_DIR),
        telemetry_export=telemetry_export,
    )


def test_bootstrap_logs_where_emails_go(capsys: pytest.CaptureFixture[str]) -> None:
    settings = dataclasses.replace(
        example_settings(),
        smtp=SmtpSettings(
            host="smtp.example",
            port=465,
            sender="hello@sender.example",
            security="ssl",
            username="login-name",
            password="secret-password",
        ),
    )

    bootstrap(settings)

    [line] = [
        line for line in capsys.readouterr().err.splitlines() if "application started" in line
    ]
    assert "sources=example-signup" in line
    assert "smtp_server=smtp.example:465" in line
    assert "smtp_security=ssl" in line
    assert "hello@sender.example" not in line
    assert "telemetry_export=False" in line
    assert "login-name" not in line
    assert "secret-password" not in line


def test_bootstrap_twice_in_a_row(dispytchr_logger: logging.Logger) -> None:
    first, second = bootstrap(example_settings()), bootstrap(example_settings())

    assert first.use_cases is not second.use_cases
    assert [h.name for h in dispytchr_logger.handlers] == ["dispytchr.stderr"]


def test_bootstrap_without_export_uses_no_op_telemetry(dispytchr_logger: logging.Logger) -> None:
    application = bootstrap(example_settings())

    disabled = Telemetry.disabled()
    assert type(application.tracer_provider) is type(disabled.tracer_provider)
    assert type(application.meter_provider) is type(disabled.meter_provider)


def test_bootstrap_with_export_uses_otlp_telemetry(
    monkeypatch: pytest.MonkeyPatch, dispytchr_logger: logging.Logger
) -> None:
    memory = InMemoryTelemetry.new()
    monkeypatch.setattr(Telemetry, "otlp", classmethod(lambda cls: memory.telemetry))

    application = bootstrap(example_settings(telemetry_export=True))

    assert application.tracer_provider is memory.telemetry.tracer_provider
    assert application.meter_provider is memory.telemetry.meter_provider
    assert [h.name for h in dispytchr_logger.handlers] == ["dispytchr.stderr", "dispytchr.export"]


def test_domain_error_is_an_exception() -> None:
    assert issubclass(DomainError, Exception)


def test_extra_origins_reach_the_catalog_and_http_settings() -> None:
    application = bootstrap(
        Settings(
            database_url=DATABASE_URL,
            smtp=SMTP,
            sources_module=EXAMPLE_SOURCES,
            templates_dir=str(EXAMPLE_TEMPLATES_DIR),
            extra_allowed_origins=("http://localhost:8080",),
            trusted_proxies=(ip_network("127.0.0.1"),),
        )
    )

    assert application.sources.get("example-signup").allows_origin("http://localhost:8080")
    assert application.http.trusted_proxies == (ip_network("127.0.0.1"),)


@pytest.mark.parametrize("api_docs", [False, True])
def test_api_docs_setting_reaches_http_settings(api_docs: bool) -> None:
    application = bootstrap(dataclasses.replace(example_settings(), api_docs=api_docs))

    assert application.http.api_docs is api_docs


OWN_SOURCES = """
from datetime import timedelta

from dispytchr.domain.model.action import EmailAction
from dispytchr.domain.model.identifiers import SourceId
from dispytchr.domain.model.source import Source, SourceKind

SOURCES = (
    Source(
        id=SourceId("my-form"),
        kind=SourceKind.PUBLIC,
        allowed_origins=("https://my.example",),
        consent_wording_version="v1",
        actions=(EmailAction("send-hello", "hello", timedelta(hours=1), {"name": "Ada"}),),
    ),
)
"""

NOTIFYING_SOURCES = """
from dispytchr.domain.model.action import NotificationAction
from dispytchr.domain.model.identifiers import SourceId
from dispytchr.domain.model.source import Source, SourceKind

SOURCES = (
    Source(
        id=SourceId("my-form"),
        kind=SourceKind.PUBLIC,
        allowed_origins=("https://my.example",),
        consent_wording_version="v1",
        actions=(NotificationAction("notify-team"),),
    ),
)
"""
WEBHOOK_URL = "https://hooks.slack.example/services/T000/B000/secret-token"


@pytest.fixture
def own_config(tmp_path: Path) -> Iterator[Path]:
    """A package `my_config` outside dispytchr, with sources and templates of its own."""
    package = tmp_path / "my_config"
    package.mkdir()
    (package / "__init__.py").write_text("", encoding="utf-8")
    (package / "sources.py").write_text(OWN_SOURCES, encoding="utf-8")
    (package / "notifying_sources.py").write_text(NOTIFYING_SOURCES, encoding="utf-8")
    templates = tmp_path / "templates"
    templates.mkdir()
    (templates / "hello.txt").write_text("Subject: Hi $name\n\nHello $name\n", encoding="utf-8")
    (templates / "hello.html").write_text("<p>Hello $name</p>", encoding="utf-8")
    sys.path.insert(0, str(tmp_path))
    yield templates
    sys.path.remove(str(tmp_path))
    for name in [m for m in sys.modules if m == "my_config" or m.startswith("my_config.")]:
        del sys.modules[name]


def test_bootstrap_serves_own_sources_with_own_templates(own_config: Path) -> None:
    application = bootstrap(
        Settings(
            database_url=DATABASE_URL,
            smtp=SMTP,
            sources_module="my_config.sources",
            templates_dir=str(own_config),
        )
    )

    assert [s.id.value for s in application.sources.all()] == ["my-form"]


def test_own_sources_without_their_templates_stop_the_application(own_config: Path) -> None:
    settings = Settings(
        database_url=DATABASE_URL,
        smtp=SMTP,
        sources_module="my_config.sources",
        templates_dir=str(EXAMPLE_TEMPLATES_DIR),
    )

    with pytest.raises(InvalidSource, match=r"my-form.*send-hello.*'hello'"):
        bootstrap(settings)


def notifying_settings(own_config: Path, webhook_url: str = "") -> Settings:
    return Settings(
        database_url=DATABASE_URL,
        smtp=SMTP,
        sources_module="my_config.notifying_sources",
        templates_dir=str(own_config),
        slack_webhook_url=webhook_url,
    )


def test_notification_action_without_webhook_stops_the_application(own_config: Path) -> None:
    with pytest.raises(
        InvalidSource, match=r"my-form, action notify-team: .*DISPYTCHR_SLACK_WEBHOOK_URL"
    ):
        bootstrap(notifying_settings(own_config))


def test_notification_action_with_webhook_starts_and_logs_no_url(
    own_config: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    bootstrap(notifying_settings(own_config, WEBHOOK_URL))

    [line] = [
        line for line in capsys.readouterr().err.splitlines() if "application started" in line
    ]
    assert "team_notification=True" in line
    assert "secret-token" not in line
