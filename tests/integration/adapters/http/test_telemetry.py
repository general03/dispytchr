import logging
import os
from collections.abc import Iterator

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from opentelemetry.trace import SpanKind, StatusCode

from dispytchr.adapters.inbound.http import create_app, instrument_app
from dispytchr.adapters.inbound.http.settings import HttpSettings
from dispytchr.application.ports.inbound.capture_request import (
    CaptureResult,
    IncomingCustomerRequest,
)
from dispytchr.application.use_cases import UseCases
from dispytchr.application.use_cases.export_newsletter_contacts import ExportNewsletterContacts
from dispytchr.domain.model.source import RateLimit
from tests.unit.fakes import (
    EXAMPLE_ORIGIN,
    SERVER_KEY,
    FakeEmailSender,
    FakeSourceCatalog,
    FakeStore,
    FixedClock,
    SequentialIds,
    example_server_source,
    example_source,
    welcome_action,
)
from tests.unit.in_memory_telemetry import InMemoryTelemetry

pytestmark = pytest.mark.integration

URL = "/sources/example-signup/requests"
ROUTE = "/sources/{source_id}/requests"
ALLOWED = {"Origin": EXAMPLE_ORIGIN}
ALICE = {"email": "alice@example.com"}


@pytest.fixture
def memory() -> InMemoryTelemetry:
    return InMemoryTelemetry.new()


@pytest.fixture
def sources() -> FakeSourceCatalog:
    return FakeSourceCatalog(
        [example_source(RateLimit(max_requests=3, window_seconds=60), (welcome_action(),))]
    )


def traced(app: FastAPI, memory: InMemoryTelemetry) -> Iterator[TestClient]:
    instrument_app(app, memory.telemetry.tracer_provider, memory.telemetry.meter_provider)
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def traced_client(app: FastAPI, memory: InMemoryTelemetry) -> Iterator[TestClient]:
    yield from traced(app, memory)


def server_spans(memory: InMemoryTelemetry) -> list[tuple[str, object]]:
    return [
        (span.name, (span.attributes or {}).get("http.response.status_code"))
        for span in memory.spans()
        if span.kind is SpanKind.SERVER
    ]


def test_request_span_is_named_after_the_route(
    traced_client: TestClient, memory: InMemoryTelemetry
) -> None:
    response = traced_client.post(URL, json=ALICE, headers=ALLOWED)

    assert response.status_code == 201
    assert server_spans(memory) == [(f"POST {ROUTE}", 201)]
    request_span = memory.span(f"POST {ROUTE}")
    assert (request_span.attributes or {})["http.route"] == ROUTE
    assert request_span.status.status_code is StatusCode.UNSET


def test_no_receive_or_send_spans(traced_client: TestClient, memory: InMemoryTelemetry) -> None:
    traced_client.post(URL, json=ALICE, headers=ALLOWED)

    assert [s.name for s in memory.spans()] == [f"POST {ROUTE}"]


def test_health_check_is_not_traced(traced_client: TestClient, memory: InMemoryTelemetry) -> None:
    assert traced_client.get("/health").status_code == 200

    assert memory.spans() == ()
    assert memory.metric_points("http.server.request.duration") == []


def test_request_duration_is_recorded_per_status_code(
    traced_client: TestClient, memory: InMemoryTelemetry
) -> None:
    traced_client.post(URL, json=ALICE, headers=ALLOWED)
    traced_client.post(URL, json={"email": "bob@example.com"}, headers=ALLOWED)
    traced_client.post(URL, json=ALICE, headers=ALLOWED)
    traced_client.post(URL, json=ALICE, headers=ALLOWED)

    points = memory.metric_points("http.server.request.duration")
    assert sorted(points, key=lambda p: int(str(p["http.response.status_code"]))) == [
        {
            "http.route": ROUTE,
            "http.request.method": "POST",
            "http.response.status_code": status,
            "value": count,
        }
        for status, count in ((201, 3), (429, 1))
    ]


class FailingCapture:
    def execute(self, incoming: IncomingCustomerRequest) -> CaptureResult:
        raise RuntimeError(f"duplicate key: Key (email)=({incoming.email}) already exists")


class IdleWorker:
    def run_next(self) -> bool:
        return False


def failing_use_cases() -> UseCases:
    store = FakeStore()
    return UseCases(
        capture_request=FailingCapture(),
        run_pending_actions=IdleWorker(),
        export_newsletter_contacts=ExportNewsletterContacts(
            unit_of_work=store.unit_of_work, clock=FixedClock(), sender=FakeEmailSender()
        ),
    )


@pytest.fixture
def failing_client(memory: InMemoryTelemetry) -> Iterator[TestClient]:
    sources = FakeSourceCatalog([example_source()])
    app = create_app(
        failing_use_cases(),
        sources=sources,
        ids=SequentialIds(),
        settings=HttpSettings(),
    )
    yield from traced(app, memory)


def test_unhandled_error_answers_a_plain_500(failing_client: TestClient) -> None:
    response = failing_client.post(URL, json=ALICE, headers=ALLOWED)

    assert response.status_code == 500
    assert response.text == "Internal Server Error"
    assert response.headers["access-control-allow-origin"] == EXAMPLE_ORIGIN


def test_unhandled_error_is_logged_without_its_message(
    failing_client: TestClient, memory: InMemoryTelemetry, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.INFO, logger="dispytchr"):
        failing_client.post(URL, json=ALICE, headers=ALLOWED)

    [record] = [r for r in caplog.records if r.levelno == logging.ERROR]
    assert record.getMessage() == "unhandled error"
    assert getattr(record, "exception.type") == "RuntimeError"
    stacktrace = getattr(record, "exception.stacktrace")
    assert '  File "' in stacktrace
    assert "in execute" in stacktrace
    assert record.exc_info is None
    assert "alice@example.com" not in caplog.text
    assert "alice@example.com" not in str(vars(record))


def test_unhandled_error_marks_the_request_span(
    failing_client: TestClient, memory: InMemoryTelemetry
) -> None:
    failing_client.post(URL, json=ALICE, headers=ALLOWED)

    request_span = memory.span(f"POST {ROUTE}")
    assert (request_span.attributes or {})["http.response.status_code"] == 500
    assert request_span.status.status_code is StatusCode.ERROR
    assert request_span.events == ()


@pytest.mark.parametrize(
    ("before", "after"), [(None, "http"), ("database", "database,http"), ("http/dup", "http/dup")]
)
def test_instrument_app_asks_for_stable_http_conventions(
    monkeypatch: pytest.MonkeyPatch,
    memory: InMemoryTelemetry,
    app: FastAPI,
    before: str | None,
    after: str,
) -> None:
    if before is None:
        monkeypatch.delenv("OTEL_SEMCONV_STABILITY_OPT_IN", raising=False)
    else:
        monkeypatch.setenv("OTEL_SEMCONV_STABILITY_OPT_IN", before)

    instrument_app(app, memory.telemetry.tracer_provider, memory.telemetry.meter_provider)

    assert os.environ["OTEL_SEMCONV_STABILITY_OPT_IN"] == after


class TestServerSourceKey:
    @pytest.fixture
    def sources(self) -> FakeSourceCatalog:
        return FakeSourceCatalog([example_server_source()])

    @pytest.mark.parametrize("key", [SERVER_KEY, "wrong-key"], ids=["accepted", "refused"])
    def test_key_is_neither_traced_nor_logged(
        self,
        traced_client: TestClient,
        memory: InMemoryTelemetry,
        caplog: pytest.LogCaptureFixture,
        key: str,
    ) -> None:
        with caplog.at_level(logging.DEBUG):
            traced_client.post(
                "/sources/example-backend/requests",
                json=ALICE,
                headers={"Authorization": f"Bearer {key}"},
            )

        assert memory.spans()
        for span in memory.spans():
            assert key not in str(span.attributes)
            assert key not in str([event.attributes for event in span.events])
        assert key not in caplog.text
        assert key not in str([vars(record) for record in caplog.records])
