"""No personal data in telemetry, through the real wiring of `bootstrap()`.

A submission from a known IP for a known email runs against PostgreSQL with every
instrumentation on, then a database error quoting that email is forced. Neither the IP
nor the email may appear in any exported span, metric or log record, nor on standard
error. A library upgrade that records a new attribute with personal data fails here.
"""

from collections.abc import Iterator
from ipaddress import ip_network

import pytest
from fastapi.testclient import TestClient
from opentelemetry.trace import StatusCode
from sqlalchemy import Engine, text
from sqlalchemy.exc import DBAPIError

from dispytchr.adapters.inbound.http import create_app, instrument_app
from dispytchr.adapters.outbound.email.templates import EXAMPLE_TEMPLATES_DIR
from dispytchr.adapters.outbound.telemetry.setup import Telemetry
from dispytchr.bootstrap import Application, bootstrap
from dispytchr.settings import Settings, SmtpSettings
from tests.unit.fakes import EXAMPLE_ORIGIN
from tests.unit.in_memory_telemetry import InMemoryTelemetry

pytestmark = pytest.mark.integration

CLIENT_IP = "203.0.113.7"
PROXY_IP = "127.0.0.1"
EMAIL = "alice@example.com"
URL = "/sources/example-signup/requests"
# Nothing listens there: the welcome email fails fast, which exercises the error path.
CLOSED_SMTP = SmtpSettings(host="127.0.0.1", sender="hello@sender.example", port=9, security="none")

QUOTING_TRIGGER = """
CREATE FUNCTION reject_contact() RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION 'contact % rejected', NEW.email;
END;
$$ LANGUAGE plpgsql;
CREATE TRIGGER reject_contact BEFORE INSERT ON contacts
    FOR EACH ROW EXECUTE FUNCTION reject_contact();
"""
INSERT_CONTACT = (
    "INSERT INTO contacts (id, email, first_seen_at) VALUES (gen_random_uuid(), :email, now())"
)
DROP_TRIGGER = """
DROP TRIGGER IF EXISTS reject_contact ON contacts;
DROP FUNCTION IF EXISTS reject_contact();
"""


@pytest.fixture
def memory(monkeypatch: pytest.MonkeyPatch) -> InMemoryTelemetry:
    memory = InMemoryTelemetry.new()
    monkeypatch.setattr(Telemetry, "otlp", classmethod(lambda cls: memory.telemetry))
    return memory


@pytest.fixture
def application(engine: Engine, database_url: str, memory: InMemoryTelemetry) -> Application:
    return bootstrap(
        Settings(
            database_url=database_url,
            smtp=CLOSED_SMTP,
            sources_module="dispytchr.sources",
            templates_dir=str(EXAMPLE_TEMPLATES_DIR),
            trusted_proxies=(ip_network(PROXY_IP),),
            telemetry_export=True,
        )
    )


@pytest.fixture
def client(application: Application) -> Iterator[TestClient]:
    app = create_app(
        application.use_cases,
        sources=application.sources,
        ids=application.ids,
        settings=application.http,
    )
    instrument_app(app, application.tracer_provider, application.meter_provider)
    with TestClient(app, client=(PROXY_IP, 50000)) as test_client:
        yield test_client


@pytest.fixture
def quoting_database_error(engine: Engine) -> Iterator[None]:
    with engine.begin() as connection:
        connection.execute(text(DROP_TRIGGER))
        connection.execute(text(QUOTING_TRIGGER))
    yield
    with engine.begin() as connection:
        connection.execute(text(DROP_TRIGGER))


def submit(client: TestClient, email: str = EMAIL) -> int:
    response = client.post(
        URL,
        json={"email": email, "newsletter_consent": True},
        headers={
            "Origin": EXAMPLE_ORIGIN,
            "X-Forwarded-For": CLIENT_IP,
            "User-Agent": f"Mozilla/5.0 ({EMAIL})",
        },
    )
    return response.status_code


def test_submission_and_its_action_report_no_ip_and_no_email(
    client: TestClient,
    application: Application,
    memory: InMemoryTelemetry,
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert submit(client) == 201
    assert application.use_cases.run_pending_actions.run_next() is True

    names = {span.name for span in memory.spans()}
    assert {"POST /sources/{source_id}/requests", "action send-welcome", "email send"} <= names
    assert any(span.name.startswith("INSERT") for span in memory.spans())
    assert memory.metric_points("dispytchr.requests.captured")
    assert memory.logs()
    assert_no_personal_data(memory, capsys)


def test_database_error_quoting_the_email_is_reported_without_it(
    client: TestClient,
    engine: Engine,
    memory: InMemoryTelemetry,
    capsys: pytest.CaptureFixture[str],
    quoting_database_error: None,
) -> None:
    with pytest.raises(DBAPIError, match=EMAIL), engine.begin() as connection:
        connection.execute(text(INSERT_CONTACT), {"email": EMAIL})

    assert submit(client) == 500

    [error] = [r for r in memory.logs() if r.log_record.body == "unhandled error"]
    attributes = dict(error.log_record.attributes or {})
    assert attributes["exception.type"] == "ProgrammingError"
    assert '  File "' in str(attributes["exception.stacktrace"])
    request_span = memory.span("POST /sources/{source_id}/requests")
    assert request_span.context is not None
    assert error.log_record.trace_id == request_span.context.trace_id
    [failed_insert] = [
        s
        for s in memory.spans()
        if s.status.status_code is StatusCode.ERROR and s.name.startswith("INSERT")
    ]
    assert failed_insert.status.description is None
    assert_no_personal_data(memory, capsys)


def assert_no_personal_data(memory: InMemoryTelemetry, capsys: pytest.CaptureFixture[str]) -> None:
    exported = memory.serialized()
    stderr = capsys.readouterr().err
    for value in (CLIENT_IP, EMAIL):
        assert value not in exported
        assert value not in stderr
