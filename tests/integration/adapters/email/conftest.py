import time
from collections.abc import Iterator
from dataclasses import dataclass

import httpx
import pytest
from testcontainers.core.container import DockerContainer

MAILPIT_IMAGE = "axllent/mailpit:v1.27"
SMTP_PORT = 1025
API_PORT = 8025


@dataclass(frozen=True)
class Mailpit:
    host: str
    smtp_port: int
    api: httpx.Client

    def messages(self) -> list[dict[str, object]]:
        listing = self.api.get("/api/v1/messages").json()
        return [self.api.get(f"/api/v1/message/{m['ID']}").json() for m in listing["messages"]]


def _wait_until_ready(api: httpx.Client, timeout: float = 30) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            if api.get("/readyz").status_code == 200:
                return
        except httpx.TransportError:
            pass
        time.sleep(0.2)
    raise TimeoutError("mailpit did not start")


@pytest.fixture(scope="session")
def mailpit_container() -> Iterator[Mailpit]:
    container = (
        DockerContainer(MAILPIT_IMAGE)
        .with_exposed_ports(SMTP_PORT, API_PORT)
        # Accept any login over plain SMTP, so the authenticated path can be tested.
        .with_env("MP_SMTP_AUTH_ACCEPT_ANY", "1")
        .with_env("MP_SMTP_AUTH_ALLOW_INSECURE", "1")
        # Refuse any other recipient domain, to test a refusal in the middle of the exchange.
        .with_env("MP_SMTP_ALLOWED_RECIPIENTS", r"@example\.com$")
    )
    with container:
        host = container.get_container_host_ip()
        base_url = f"http://{host}:{container.get_exposed_port(API_PORT)}"
        with httpx.Client(base_url=base_url, timeout=5) as api:
            _wait_until_ready(api)
            yield Mailpit(host, int(container.get_exposed_port(SMTP_PORT)), api)


@pytest.fixture
def mailpit(mailpit_container: Mailpit) -> Mailpit:
    mailpit_container.api.delete("/api/v1/messages")
    return mailpit_container
