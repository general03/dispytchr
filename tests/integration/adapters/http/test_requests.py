from collections.abc import Iterator
from datetime import timedelta
from ipaddress import ip_network
from uuid import UUID

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from dispytchr.adapters.inbound.http.settings import HttpSettings
from dispytchr.application.ports.inbound.run_pending_actions import RunPendingActionsPort
from dispytchr.domain.model.action_attempt import AttemptOutcome
from dispytchr.domain.model.contact import ConsentPurpose
from dispytchr.domain.model.identifiers import SourceId
from dispytchr.domain.model.source import RateLimit
from tests.unit.fakes import (
    EXAMPLE_ORIGIN,
    SERVER_KEY,
    FakeActionDispatcher,
    FakeCaptureObserver,
    FakeSourceCatalog,
    FakeStore,
    FixedClock,
    example_server_source,
    example_source,
    welcome_action,
)

pytestmark = pytest.mark.integration

URL = "/sources/example-signup/requests"
ALLOWED = {"Origin": EXAMPLE_ORIGIN}
ALICE = {"email": "alice@example.com"}


def assert_nothing_stored(store: FakeStore) -> None:
    assert store.contacts == {}
    assert store.requests == []
    assert store.commits == 0


# Request submission contract


def test_valid_submission(client: TestClient, store: FakeStore) -> None:
    response = client.post(
        URL, json={"email": "alice@example.com", "newsletter_consent": True}, headers=ALLOWED
    )

    assert response.status_code == 201
    request_id = UUID(response.json()["request_id"])
    [request] = store.requests
    assert request.id.value == request_id
    assert request.source_id == SourceId("example-signup")
    contact = store.contact_by_email("alice@example.com")
    assert contact is not None
    consent = contact.active_consent(ConsentPurpose.NEWSLETTER)
    assert consent is not None
    assert consent.proofs[0].request_id == request.id


def test_newsletter_consent_defaults_to_false(client: TestClient, store: FakeStore) -> None:
    response = client.post(URL, json={"email": "alice@example.com"}, headers=ALLOWED)

    assert response.status_code == 201
    contact = store.contact_by_email("alice@example.com")
    assert contact is not None
    assert contact.active_consent(ConsentPurpose.NEWSLETTER) is None


def test_newsletter_consent_must_be_a_real_boolean(client: TestClient, store: FakeStore) -> None:
    response = client.post(
        URL, json={"email": "alice@example.com", "newsletter_consent": "yes"}, headers=ALLOWED
    )

    assert response.status_code == 422
    assert_nothing_stored(store)


def test_unknown_source(client: TestClient, store: FakeStore) -> None:
    response = client.post(
        "/sources/unknown/requests", json={"email": "alice@example.com"}, headers=ALLOWED
    )

    assert response.status_code == 404
    assert response.json() == {"detail": "unknown source: 'unknown'"}
    assert_nothing_stored(store)


def test_invalid_email(client: TestClient, store: FakeStore) -> None:
    response = client.post(URL, json={"email": "not-an-email"}, headers=ALLOWED)

    assert response.status_code == 422
    assert "invalid email address" in response.json()["detail"]
    assert_nothing_stored(store)


def test_missing_email(client: TestClient, store: FakeStore) -> None:
    response = client.post(URL, json={}, headers=ALLOWED)

    assert response.status_code == 422
    assert response.json() == {"detail": "email: Field required"}
    assert_nothing_stored(store)


def test_malformed_json(client: TestClient, store: FakeStore) -> None:
    response = client.post(
        URL, content=b"{not json", headers={**ALLOWED, "Content-Type": "application/json"}
    )

    assert response.status_code == 422
    assert isinstance(response.json()["detail"], str)
    assert_nothing_stored(store)


def test_oversized_body(client: TestClient, store: FakeStore) -> None:
    response = client.post(
        URL, json={"email": "alice@example.com", "website": "x" * 4096}, headers=ALLOWED
    )

    assert response.status_code == 413
    assert response.json() == {"detail": "request body larger than 4096 bytes"}
    assert response.headers["access-control-allow-origin"] == EXAMPLE_ORIGIN
    assert_nothing_stored(store)


def test_oversized_chunked_body(client: TestClient, store: FakeStore) -> None:
    def chunks() -> object:
        yield b'{"email": "alice@example.com", "website": "'
        for _ in range(10):
            yield b"x" * 1024
        yield b'"}'

    response = client.post(
        URL,
        content=chunks(),  # type: ignore[arg-type]
        headers={**ALLOWED, "Content-Type": "application/json"},
    )

    assert response.status_code == 413
    assert_nothing_stored(store)


def test_body_at_the_limit_is_accepted(client: TestClient) -> None:
    body = b'{"email": "alice@example.com", "website": ""}'
    padded = body[:-1] + b" " * (4096 - len(body)) + b"}"

    response = client.post(
        URL, content=padded, headers={**ALLOWED, "Content-Type": "application/json"}
    )

    assert len(padded) == 4096
    assert response.status_code == 201


class TestActions:
    @pytest.fixture
    def sources(self) -> FakeSourceCatalog:
        return FakeSourceCatalog([example_source(actions=(welcome_action(),))])

    def test_actions_are_queued_not_run(
        self, client: TestClient, store: FakeStore, dispatcher: FakeActionDispatcher
    ) -> None:
        response = client.post(URL, json=ALICE, headers=ALLOWED)

        assert response.status_code == 201
        assert set(response.json()) == {"request_id"}
        assert dispatcher.runs == []
        assert [p.action_name for p in store.queued()] == ["send-welcome"]

    def test_action_skipped_by_its_cooldown_answers_like_a_success(
        self,
        client: TestClient,
        store: FakeStore,
        dispatcher: FakeActionDispatcher,
        clock: FixedClock,
        worker: RunPendingActionsPort,
    ) -> None:
        sent = client.post(URL, json=ALICE, headers=ALLOWED)
        worker.run_next()
        clock.advance(timedelta(minutes=10))

        skipped = client.post(URL, json=ALICE, headers=ALLOWED)
        worker.run_next()

        assert sent.status_code == skipped.status_code == 201
        assert set(skipped.json()) == set(sent.json()) == {"request_id"}
        assert len(dispatcher.runs) == 1
        assert [a.outcome for a in store.attempts] == [
            AttemptOutcome.SUCCEEDED,
            AttemptOutcome.SKIPPED,
        ]

    def test_action_failure_answers_201_and_is_retried_later(
        self,
        client: TestClient,
        store: FakeStore,
        dispatcher: FakeActionDispatcher,
        worker: RunPendingActionsPort,
    ) -> None:
        dispatcher.failing = {"send-welcome"}

        response = client.post(URL, json=ALICE, headers=ALLOWED)
        worker.run_next()

        assert response.status_code == 201
        [request] = store.requests
        assert UUID(response.json()["request_id"]) == request.id.value
        assert response.headers["access-control-allow-origin"] == EXAMPLE_ORIGIN
        [pending] = store.queued()
        assert (pending.tries, pending.last_error) == (1, "smtp connection refused")

    def test_honeypot_runs_no_action(
        self, client: TestClient, store: FakeStore, dispatcher: FakeActionDispatcher
    ) -> None:
        response = client.post(
            URL, json={"email": "bot@example.com", "website": "http://spam"}, headers=ALLOWED
        )

        assert response.status_code == 201
        assert dispatcher.runs == []
        assert store.queued() == []
        assert_nothing_stored(store)


# Origin restriction for public sources


def test_allowed_origin(client: TestClient) -> None:
    response = client.post(URL, json={"email": "alice@example.com"}, headers=ALLOWED)

    assert response.status_code == 201
    assert response.headers["access-control-allow-origin"] == EXAMPLE_ORIGIN


def test_foreign_origin(client: TestClient, store: FakeStore) -> None:
    response = client.post(
        URL, json={"email": "alice@example.com"}, headers={"Origin": "https://evil.example"}
    )

    assert response.status_code == 403
    assert response.json() == {"detail": "origin not allowed"}
    assert "access-control-allow-origin" not in response.headers
    assert_nothing_stored(store)


def test_missing_origin(client: TestClient, store: FakeStore) -> None:
    response = client.post(URL, json={"email": "alice@example.com"})

    assert response.status_code == 403
    assert_nothing_stored(store)


def test_preflight(client: TestClient) -> None:
    response = client.options(
        URL,
        headers={
            **ALLOWED,
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "Content-Type",
        },
    )

    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == EXAMPLE_ORIGIN
    assert "POST" in response.headers["access-control-allow-methods"]
    assert "content-type" in response.headers["access-control-allow-headers"].lower()


def test_preflight_from_foreign_origin_is_refused(client: TestClient) -> None:
    response = client.options(
        URL,
        headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "POST"},
    )

    assert response.status_code == 400
    assert "access-control-allow-origin" not in response.headers


class TestExtraOrigin:
    @pytest.fixture
    def sources(self) -> FakeSourceCatalog:
        return FakeSourceCatalog([example_source().with_extra_origins(["http://localhost:8080"])])

    def test_extra_origin_is_accepted(self, client: TestClient) -> None:
        local = {"Origin": "http://localhost:8080"}

        declared = client.post(URL, json={"email": "a@example.com"}, headers=ALLOWED)
        extra = client.post(URL, json={"email": "b@example.com"}, headers=local)

        assert declared.status_code == extra.status_code == 201
        assert extra.headers["access-control-allow-origin"] == "http://localhost:8080"


# Rate limiting of public sources


def test_under_the_limit(client: TestClient, store: FakeStore) -> None:
    responses = [
        client.post(URL, json={"email": f"user{n}@example.com"}, headers=ALLOWED) for n in range(5)
    ]

    assert [r.status_code for r in responses] == [201] * 5
    assert len(store.requests) == 5


def test_over_the_limit(client: TestClient, store: FakeStore) -> None:
    for n in range(5):
        client.post(URL, json={"email": f"user{n}@example.com"}, headers=ALLOWED)

    response = client.post(URL, json={"email": "user6@example.com"}, headers=ALLOWED)

    assert response.status_code == 429
    assert 1 <= int(response.headers["retry-after"]) <= 600
    assert response.headers["access-control-allow-origin"] == EXAMPLE_ORIGIN
    assert len(store.requests) == 5
    assert store.contact_by_email("user6@example.com") is None


class TestConfigurableLimit:
    @pytest.fixture
    def sources(self) -> FakeSourceCatalog:
        return FakeSourceCatalog([example_source(RateLimit(max_requests=2, window_seconds=60))])

    def test_limit_is_per_source(self, client: TestClient) -> None:
        codes = [
            client.post(URL, json={"email": "a@example.com"}, headers=ALLOWED).status_code
            for _ in range(3)
        ]

        assert codes == [201, 201, 429]


class TestBehindTrustedProxy:
    @pytest.fixture
    def settings(self) -> HttpSettings:
        return HttpSettings(trusted_proxies=(ip_network("10.0.0.0/8"),))

    @pytest.fixture
    def client(self, app: FastAPI) -> Iterator[TestClient]:
        with TestClient(app, client=("10.0.0.2", 50000)) as proxied:
            yield proxied

    def test_limit_is_per_forwarded_client_ip(self, client: TestClient) -> None:
        def post(ip: str) -> int:
            headers = {**ALLOWED, "X-Forwarded-For": ip}
            return client.post(URL, json={"email": "a@example.com"}, headers=headers).status_code

        first_client = [post("203.0.113.1") for _ in range(6)]
        other_client = post("203.0.113.2")

        assert first_client == [201] * 5 + [429]
        assert other_client == 201


def test_ip_is_not_persisted(client: TestClient, store: FakeStore) -> None:
    client.post(
        URL,
        json={"email": "alice@example.com", "newsletter_consent": True},
        headers={**ALLOWED, "X-Forwarded-For": "198.51.100.7"},
    )

    stored = repr(store.contacts) + repr(store.requests)
    assert "198.51.100.7" not in stored
    assert "testclient" not in stored


# Honeypot


def test_bot_fills_the_honeypot(
    client: TestClient, store: FakeStore, observer: FakeCaptureObserver
) -> None:
    response = client.post(
        URL, json={"email": "bot@example.com", "website": "http://spam"}, headers=ALLOWED
    )

    assert response.status_code == 201
    UUID(response.json()["request_id"])
    assert_nothing_stored(store)
    assert observer.captured == []


def test_honeypot_is_excluded_from_the_payload(client: TestClient, store: FakeStore) -> None:
    client.post(URL, json={"email": "alice@example.com", "website": ""}, headers=ALLOWED)

    [request] = store.requests
    assert "website" not in request.payload


# Contract


def test_openapi_documents_every_status(app: FastAPI) -> None:
    # Read from the app: the schema is built even when its route is not served.
    operation = app.openapi()["paths"][URL.replace("example-signup", "{source_id}")]["post"]

    assert set(operation["responses"]) == {"201", "401", "403", "404", "413", "422", "429"}

    def schema(status: str) -> object:
        return operation["responses"][status]["content"]["application/json"]["schema"]

    for status in ("403", "404", "413", "422", "429"):
        assert schema(status) == {"$ref": "#/components/schemas/ErrorResponse"}
    assert schema("201") == {"$ref": "#/components/schemas/SubmissionResponse"}
    assert operation["requestBody"]["content"]["application/json"]["schema"] == {
        "$ref": "#/components/schemas/SubmissionRequest"
    }


# Server sources: key check


SERVER_URL = "/sources/example-backend/requests"
BEARER = {"Authorization": f"Bearer {SERVER_KEY}"}


class TestServerSource:
    @pytest.fixture
    def sources(self) -> FakeSourceCatalog:
        return FakeSourceCatalog([example_source(), example_server_source()])

    def test_right_key_without_origin_is_captured(
        self, client: TestClient, store: FakeStore
    ) -> None:
        response = client.post(
            SERVER_URL,
            json={"email": "alice@example.com", "newsletter_consent": True},
            headers=BEARER,
        )

        assert response.status_code == 201
        [request] = store.requests
        assert request.source_id == SourceId("example-backend")
        contact = store.contact_by_email("alice@example.com")
        assert contact is not None
        consent = contact.active_consent(ConsentPurpose.NEWSLETTER)
        assert consent is not None
        assert consent.proofs[0].request_id == request.id

    def test_scheme_is_case_insensitive(self, client: TestClient) -> None:
        response = client.post(
            SERVER_URL, json=ALICE, headers={"Authorization": f"bearer {SERVER_KEY}"}
        )

        assert response.status_code == 201

    @pytest.mark.parametrize(
        "headers",
        [
            pytest.param({}, id="missing"),
            pytest.param({"Authorization": "Bearer wrong-key"}, id="wrong-key"),
            pytest.param({"Authorization": "Bearer "}, id="empty-token"),
            pytest.param({"Authorization": f"Basic {SERVER_KEY}"}, id="basic-scheme"),
            pytest.param({"Authorization": SERVER_KEY}, id="no-scheme"),
            pytest.param({"Origin": EXAMPLE_ORIGIN}, id="origin-only"),
        ],
    )
    def test_refused_key(
        self, client: TestClient, store: FakeStore, headers: dict[str, str]
    ) -> None:
        response = client.post(SERVER_URL, json=ALICE, headers=headers)

        assert response.status_code == 401
        assert response.headers["www-authenticate"] == "Bearer"
        assert SERVER_KEY not in response.text
        assert_nothing_stored(store)

    def test_key_on_a_public_source_is_not_enough(
        self, client: TestClient, store: FakeStore
    ) -> None:
        response = client.post(URL, json=ALICE, headers=BEARER)

        assert response.status_code == 403
        assert_nothing_stored(store)

    def test_unknown_source_with_a_key(self, client: TestClient) -> None:
        response = client.post("/sources/unknown/requests", json=ALICE, headers=BEARER)

        assert response.status_code == 404

    def test_server_source_adds_no_cors_origin(self, client: TestClient) -> None:
        response = client.options(
            SERVER_URL,
            headers={"Origin": "https://backend.example", "Access-Control-Request-Method": "POST"},
        )

        assert "access-control-allow-origin" not in response.headers


class TestServerSourceRateLimit:
    @pytest.fixture
    def sources(self) -> FakeSourceCatalog:
        return FakeSourceCatalog(
            [example_server_source(RateLimit(max_requests=2, window_seconds=60))]
        )

    def test_over_the_limit(self, client: TestClient, store: FakeStore) -> None:
        codes = [
            client.post(
                SERVER_URL, json={"email": f"user{n}@example.com"}, headers=BEARER
            ).status_code
            for n in range(3)
        ]

        assert codes == [201, 201, 429]
        assert len(store.requests) == 2

    def test_wrong_keys_do_not_use_the_limit(self, client: TestClient) -> None:
        wrong = {"Authorization": "Bearer wrong-key"}
        refused = [client.post(SERVER_URL, json=ALICE, headers=wrong).status_code for _ in range(5)]

        accepted = client.post(SERVER_URL, json=ALICE, headers=BEARER)

        assert refused == [401] * 5
        assert accepted.status_code == 201
