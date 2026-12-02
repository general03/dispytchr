from collections.abc import Callable, Sequence

import pytest

from dispytchr import export_newsletter
from dispytchr.adapters.outbound.email.templates import EXAMPLE_TEMPLATES_DIR
from dispytchr.application.ports.inbound.newsletter_export import ExportNewsletterContactsPort
from dispytchr.application.use_cases.export_newsletter_contacts import ExportNewsletterContacts


def test_entry_point_hands_the_wired_use_case_to_the_command(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Neither the engine nor the SMTP sender connects until first used.
    monkeypatch.setenv("DISPYTCHR_DATABASE_URL", "postgresql+psycopg://u:p@localhost:5432/d")
    monkeypatch.setenv("DISPYTCHR_SMTP_HOST", "localhost")
    monkeypatch.setenv("DISPYTCHR_SMTP_FROM", "hello@sender.example")
    monkeypatch.setenv("DISPYTCHR_SOURCES_MODULE", "dispytchr.sources")
    monkeypatch.setenv("DISPYTCHR_TEMPLATES_DIR", str(EXAMPLE_TEMPLATES_DIR))
    monkeypatch.delenv("OTEL_EXPORTER_OTLP_ENDPOINT", raising=False)
    built: list[ExportNewsletterContactsPort] = []

    def fake_export_newsletter(
        build_export: Callable[[], ExportNewsletterContactsPort],
        argv: Sequence[str] | None = None,
    ) -> None:
        built.append(build_export())

    monkeypatch.setattr(export_newsletter, "export_newsletter", fake_export_newsletter)

    export_newsletter.main()

    [export] = built
    assert isinstance(export, ExportNewsletterContacts)
