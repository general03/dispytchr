import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

import dispytchr
from dispytchr.adapters.inbound.http.settings import HttpSettings
from dispytchr.adapters.outbound.email.templates import EXAMPLE_TEMPLATES_DIR

pytestmark = pytest.mark.integration

API_DOCS_PATHS = ("/openapi.json", "/docs", "/redoc")


def test_health(client: TestClient) -> None:
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "version": dispytchr.__version__}


@pytest.mark.parametrize("path", API_DOCS_PATHS)
def test_api_docs_are_not_served_by_default(client: TestClient, path: str) -> None:
    assert client.get(path).status_code == 404


class TestWithApiDocs:
    @pytest.fixture
    def settings(self) -> HttpSettings:
        return HttpSettings(api_docs=True)

    @pytest.mark.parametrize("path", API_DOCS_PATHS)
    def test_api_docs_are_served(self, client: TestClient, path: str) -> None:
        assert client.get(path).status_code == 200

    def test_openapi_schema_lists_the_routes(self, client: TestClient) -> None:
        assert "/health" in client.get("/openapi.json").json()["paths"]


def test_asgi_entrypoint_exposes_app(monkeypatch: pytest.MonkeyPatch) -> None:
    # Neither the engine nor the SMTP sender connects until first used.
    monkeypatch.setenv("DISPYTCHR_DATABASE_URL", "postgresql+psycopg://u:p@localhost:5432/d")
    monkeypatch.setenv("DISPYTCHR_SMTP_HOST", "localhost")
    monkeypatch.setenv("DISPYTCHR_SMTP_FROM", "hello@sender.example")
    monkeypatch.setenv("DISPYTCHR_SOURCES_MODULE", "dispytchr.sources")
    monkeypatch.setenv("DISPYTCHR_TEMPLATES_DIR", str(EXAMPLE_TEMPLATES_DIR))
    monkeypatch.delenv("OTEL_EXPORTER_OTLP_ENDPOINT", raising=False)
    from dispytchr.asgi import app

    assert isinstance(app, FastAPI)
    assert getattr(app, "_is_instrumented_by_opentelemetry", False) is True
