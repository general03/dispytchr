"""Composition root: wires adapters to ports from the settings."""

from dataclasses import dataclass
from pathlib import Path

from dispytchr.adapters.inbound.http.settings import HttpSettings
from dispytchr.adapters.outbound.email.smtp_sender import SmtpEmailSender
from dispytchr.adapters.outbound.email.templates import load_templates
from dispytchr.adapters.outbound.in_memory.source_catalog import InMemorySourceCatalog
from dispytchr.adapters.outbound.in_memory.sources_module import load_sources
from dispytchr.adapters.outbound.postgres import SqlUnitOfWorkFactory, make_engine
from dispytchr.adapters.outbound.system import SystemClock, UuidV7Generator
from dispytchr.application.ports.outbound.id_generator import IdGenerator
from dispytchr.application.ports.outbound.source_catalog import SourceCatalog
from dispytchr.application.services.email_action_executor import EmailActionExecutor
from dispytchr.application.use_cases import UseCases
from dispytchr.application.use_cases.capture_request import CaptureRequest
from dispytchr.settings import Settings


@dataclass(frozen=True, slots=True)
class Application:
    """Everything the inbound adapters need."""

    use_cases: UseCases
    sources: SourceCatalog
    ids: IdGenerator
    http: HttpSettings


def bootstrap(settings: Settings | None = None) -> Application:
    settings = settings or Settings.from_env()
    sources = InMemorySourceCatalog(
        load_sources(settings.sources_module),
        extra_allowed_origins=settings.extra_allowed_origins,
    )
    ids = UuidV7Generator()
    capture_request = CaptureRequest(
        sources=sources,
        unit_of_work=SqlUnitOfWorkFactory(make_engine(settings.database_url)),
        clock=SystemClock(),
        ids=ids,
        actions=EmailActionExecutor(
            sender=SmtpEmailSender.from_values(
                host=settings.smtp.host,
                port=settings.smtp.port,
                sender=settings.smtp.sender,
                security=settings.smtp.security,
                timeout=settings.smtp.timeout_seconds,
                username=settings.smtp.username,
                password=settings.smtp.password,
            ),
            templates=load_templates(Path(settings.templates_dir)),
            sources=sources.all(),
        ),
    )
    return Application(
        use_cases=UseCases(capture_request=capture_request),
        sources=sources,
        ids=ids,
        http=HttpSettings(trusted_proxies=settings.trusted_proxies),
    )
