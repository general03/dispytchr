from datetime import timedelta

from dispytchr.adapters.outbound.email.templates import EXAMPLE_TEMPLATES_DIR, load_templates
from dispytchr.adapters.outbound.in_memory.source_catalog import InMemorySourceCatalog
from dispytchr.application.services.email_action_executor import EmailActionExecutor
from dispytchr.domain.model.action import EmailAction
from dispytchr.domain.model.source import SourceKind
from dispytchr.sources import SOURCES
from tests.unit.fakes import FakeEmailSender


def test_catalog_builds_from_declared_sources() -> None:
    catalog = InMemorySourceCatalog(SOURCES)

    assert len(catalog.all()) == len(SOURCES)


def test_example_source_is_a_public_source() -> None:
    source = InMemorySourceCatalog(SOURCES).get("example-signup")

    assert source.kind is SourceKind.PUBLIC
    assert source.allowed_origins == ("https://www.example.org",)
    assert source.consent_wording_version
    assert (source.rate_limit.max_requests, source.rate_limit.window_seconds) == (5, 600)


def test_every_declared_action_has_its_template_and_parameters() -> None:
    catalog = InMemorySourceCatalog(SOURCES)

    assert EmailActionExecutor(
        sender=FakeEmailSender(),
        templates=load_templates(EXAMPLE_TEMPLATES_DIR),
        sources=catalog.all(),
    )


def test_example_source_sends_a_welcome_email_once_per_hour_at_most() -> None:
    [action] = InMemorySourceCatalog(SOURCES).get("example-signup").dispatch_policy.actions

    assert isinstance(action, EmailAction)
    assert (action.name, action.template) == ("send-welcome", "welcome")
    assert action.cooldown == timedelta(hours=1)
    assert action.parameters["link_url"].startswith("https://")


def test_example_server_source_accepts_no_key() -> None:
    """A shipped example must not open a door if it is served by mistake."""
    source = InMemorySourceCatalog(SOURCES).get("my-app")

    assert source.kind is SourceKind.SERVER
    assert not source.accepts_key("")
    assert not source.accepts_key(None)
    assert not source.accepts_key("any-key")
