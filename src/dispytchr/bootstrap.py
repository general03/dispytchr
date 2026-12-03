"""Composition root: wires adapters to ports from the settings."""

import logging
from dataclasses import dataclass
from pathlib import Path

from opentelemetry.metrics import MeterProvider
from opentelemetry.trace import TracerProvider

from dispytchr.adapters.inbound.http.settings import HttpSettings
from dispytchr.adapters.outbound.email.smtp_sender import SmtpEmailSender
from dispytchr.adapters.outbound.email.templates import load_templates
from dispytchr.adapters.outbound.in_memory.source_catalog import InMemorySourceCatalog
from dispytchr.adapters.outbound.in_memory.sources_module import load_sources
from dispytchr.adapters.outbound.postgres import SqlUnitOfWorkFactory, make_engine
from dispytchr.adapters.outbound.slack.webhook_notifier import SlackWebhookNotifier
from dispytchr.adapters.outbound.system import SystemClock, UuidV7Generator
from dispytchr.adapters.outbound.telemetry.capture_observer import OtelCaptureObserver
from dispytchr.adapters.outbound.telemetry.instrumented_action_dispatcher import (
    InstrumentedActionDispatcher,
)
from dispytchr.adapters.outbound.telemetry.instrumented_email_sender import (
    InstrumentedEmailSender,
)
from dispytchr.adapters.outbound.telemetry.setup import Telemetry
from dispytchr.application.ports.outbound.id_generator import IdGenerator
from dispytchr.application.ports.outbound.source_catalog import SourceCatalog
from dispytchr.application.services.action_router import ActionRouter
from dispytchr.application.services.email_action_executor import EmailActionExecutor
from dispytchr.application.services.notification_action_executor import (
    NotificationActionExecutor,
)
from dispytchr.application.use_cases import UseCases
from dispytchr.application.use_cases.capture_request import CaptureRequest
from dispytchr.application.use_cases.export_newsletter_contacts import ExportNewsletterContacts
from dispytchr.application.use_cases.run_pending_actions import RunPendingActions
from dispytchr.domain.errors import InvalidSource
from dispytchr.settings import ENV_PREFIX, Settings

_logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class Application:
    """Everything the inbound adapters need."""

    use_cases: UseCases
    sources: SourceCatalog
    ids: IdGenerator
    http: HttpSettings
    tracer_provider: TracerProvider
    meter_provider: MeterProvider


def bootstrap(settings: Settings | None = None) -> Application:
    settings = settings or Settings.from_env()
    telemetry = Telemetry.otlp() if settings.telemetry_export else Telemetry.disabled()
    telemetry.configure_logging()
    sources = InMemorySourceCatalog(
        load_sources(settings.sources_module),
        extra_allowed_origins=settings.extra_allowed_origins,
    )
    engine = make_engine(settings.database_url)
    telemetry.instrument_engine(engine)
    sender = SmtpEmailSender.from_values(
        host=settings.smtp.host,
        port=settings.smtp.port,
        sender=settings.smtp.sender,
        security=settings.smtp.security,
        timeout=settings.smtp.timeout_seconds,
        username=settings.smtp.username,
        password=settings.smtp.password,
    )
    email_sender = InstrumentedEmailSender(sender, telemetry.tracer_provider)
    actions = ActionRouter(
        emails=EmailActionExecutor(
            sender=email_sender,
            templates=load_templates(Path(settings.templates_dir)),
            sources=sources.all(),
        ),
        notifications=_notification_executor(settings, sources),
    )
    ids = UuidV7Generator()
    unit_of_work = SqlUnitOfWorkFactory(engine)
    clock = SystemClock()
    observer = OtelCaptureObserver(telemetry.meter_provider)
    use_cases = UseCases(
        capture_request=CaptureRequest(
            sources=sources, unit_of_work=unit_of_work, clock=clock, ids=ids, observer=observer
        ),
        run_pending_actions=RunPendingActions(
            sources=sources,
            unit_of_work=unit_of_work,
            clock=clock,
            actions=InstrumentedActionDispatcher(
                actions, telemetry.tracer_provider, telemetry.meter_provider
            ),
            observer=observer,
        ),
        export_newsletter_contacts=ExportNewsletterContacts(
            unit_of_work=unit_of_work, clock=clock, sender=email_sender
        ),
    )
    _log_start(settings, sources)
    return Application(
        use_cases=use_cases,
        sources=sources,
        ids=ids,
        http=HttpSettings(trusted_proxies=settings.trusted_proxies, api_docs=settings.api_docs),
        tracer_provider=telemetry.tracer_provider,
        meter_provider=telemetry.meter_provider,
    )


def _notification_executor(
    settings: Settings, sources: SourceCatalog
) -> NotificationActionExecutor:
    url = settings.slack_webhook_url
    try:
        return NotificationActionExecutor(SlackWebhookNotifier(url) if url else None, sources.all())
    except InvalidSource as error:
        raise InvalidSource(f"{error}: set {ENV_PREFIX}SLACK_WEBHOOK_URL") from None


def _log_start(settings: Settings, sources: SourceCatalog) -> None:
    """Say where emails go, so a missing email is not blamed on the wrong server.

    Never logs an address, the SMTP username or password, nor the webhook URL.
    """
    _logger.info(
        "application started",
        extra={
            "sources": ",".join(source.id.value for source in sources.all()),
            "smtp_server": f"{settings.smtp.host}:{settings.smtp.port}",
            "smtp_security": settings.smtp.security,
            "telemetry_export": settings.telemetry_export,
            "team_notification": bool(settings.slack_webhook_url),
        },
    )
