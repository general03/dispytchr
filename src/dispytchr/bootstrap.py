"""Composition root: wires adapters to ports from the settings."""

from dataclasses import dataclass

from dispytchr.adapters.inbound.http.settings import HttpSettings
from dispytchr.adapters.outbound.in_memory.source_catalog import InMemorySourceCatalog
from dispytchr.adapters.outbound.postgres import SqlUnitOfWorkFactory, make_engine
from dispytchr.adapters.outbound.system import SystemClock, UuidV7Generator
from dispytchr.application.ports.outbound.id_generator import IdGenerator
from dispytchr.application.ports.outbound.source_catalog import SourceCatalog
from dispytchr.application.use_cases import UseCases
from dispytchr.application.use_cases.capture_request import CaptureRequest
from dispytchr.settings import Settings
from dispytchr.sources import SOURCES


@dataclass(frozen=True, slots=True)
class Application:
    """Everything the inbound adapters need."""

    use_cases: UseCases
    sources: SourceCatalog
    ids: IdGenerator
    http: HttpSettings


def bootstrap(settings: Settings | None = None) -> Application:
    settings = settings or Settings.from_env()
    sources = InMemorySourceCatalog(SOURCES, extra_allowed_origins=settings.extra_allowed_origins)
    ids = UuidV7Generator()
    capture_request = CaptureRequest(
        sources=sources,
        unit_of_work=SqlUnitOfWorkFactory(make_engine(settings.database_url)),
        clock=SystemClock(),
        ids=ids,
    )
    return Application(
        use_cases=UseCases(capture_request=capture_request),
        sources=sources,
        ids=ids,
        http=HttpSettings(trusted_proxies=settings.trusted_proxies),
    )
