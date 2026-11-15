from collections.abc import Iterator

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from dispytchr.adapters.inbound.http import create_app
from dispytchr.adapters.inbound.http.settings import HttpSettings
from dispytchr.application.use_cases import UseCases
from dispytchr.application.use_cases.capture_request import CaptureRequest
from tests.unit.fakes import (
    FakeActionDispatcher,
    FakeCaptureObserver,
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
def app(
    store: FakeStore,
    sources: FakeSourceCatalog,
    dispatcher: FakeActionDispatcher,
    observer: FakeCaptureObserver,
    clock: FixedClock,
    settings: HttpSettings,
) -> FastAPI:
    ids = SequentialIds()
    capture = CaptureRequest(
        sources=sources,
        unit_of_work=store.unit_of_work,
        clock=clock,
        ids=ids,
        actions=dispatcher,
        observer=observer,
    )
    return create_app(
        UseCases(capture_request=capture), sources=sources, ids=ids, settings=settings
    )


@pytest.fixture
def client(app: FastAPI) -> Iterator[TestClient]:
    with TestClient(app) as test_client:
        yield test_client
