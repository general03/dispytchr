from collections.abc import Iterator

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from dispytchr.adapters.inbound.http import create_app
from dispytchr.adapters.inbound.http.settings import HttpSettings
from dispytchr.application.ports.inbound.run_pending_actions import RunPendingActionsPort
from dispytchr.application.use_cases import UseCases
from dispytchr.application.use_cases.capture_request import CaptureRequest
from dispytchr.application.use_cases.export_newsletter_contacts import ExportNewsletterContacts
from dispytchr.application.use_cases.run_pending_actions import RunPendingActions
from tests.unit.fakes import (
    FakeActionDispatcher,
    FakeCaptureObserver,
    FakeEmailSender,
    FakeSourceCatalog,
    FakeStore,
    FixedClock,
    SequentialIds,
    example_source,
)


@pytest.fixture
def store() -> FakeStore:
    return FakeStore()


@pytest.fixture
def sources() -> FakeSourceCatalog:
    return FakeSourceCatalog([example_source()])


@pytest.fixture
def clock() -> FixedClock:
    return FixedClock()


@pytest.fixture
def dispatcher() -> FakeActionDispatcher:
    return FakeActionDispatcher()


@pytest.fixture
def observer() -> FakeCaptureObserver:
    return FakeCaptureObserver()


@pytest.fixture
def settings() -> HttpSettings:
    return HttpSettings()


@pytest.fixture
def worker(
    store: FakeStore,
    sources: FakeSourceCatalog,
    dispatcher: FakeActionDispatcher,
    observer: FakeCaptureObserver,
    clock: FixedClock,
) -> RunPendingActionsPort:
    """The worker's use case over the same store, to run what the HTTP requests queued."""
    return RunPendingActions(
        sources=sources,
        unit_of_work=store.unit_of_work,
        clock=clock,
        actions=dispatcher,
        observer=observer,
    )


@pytest.fixture
def app(
    store: FakeStore,
    sources: FakeSourceCatalog,
    observer: FakeCaptureObserver,
    clock: FixedClock,
    settings: HttpSettings,
    worker: RunPendingActionsPort,
) -> FastAPI:
    ids = SequentialIds()
    capture = CaptureRequest(
        sources=sources,
        unit_of_work=store.unit_of_work,
        clock=clock,
        ids=ids,
        observer=observer,
    )
    use_cases = UseCases(
        capture_request=capture,
        run_pending_actions=worker,
        export_newsletter_contacts=ExportNewsletterContacts(
            unit_of_work=store.unit_of_work, clock=clock, sender=FakeEmailSender()
        ),
    )
    return create_app(use_cases, sources=sources, ids=ids, settings=settings)


@pytest.fixture
def client(app: FastAPI) -> Iterator[TestClient]:
    with TestClient(app) as test_client:
        yield test_client
