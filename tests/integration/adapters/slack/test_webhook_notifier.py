import json
import socket
import threading
import time
from collections.abc import Iterator
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from dispytchr.adapters.outbound.slack.webhook_notifier import SlackWebhookNotifier
from dispytchr.application.ports.outbound.team_notifier import NotificationNotSent, TeamNotifier

pytestmark = pytest.mark.integration

SECRET_PATH = "/services/T000/B000/secret-token"


@dataclass
class Webhook:
    """A local stand-in for Slack: records the posts and answers `status` after `delay`."""

    status: int = 200
    delay: float = 0.0
    posts: list[tuple[str, dict[str, object]]] = field(default_factory=list)
    url: str = ""


@pytest.fixture
def webhook() -> Iterator[Webhook]:
    state = Webhook()

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            body = self.rfile.read(int(self.headers["Content-Length"]))
            state.posts.append((self.headers["Content-Type"], json.loads(body)))
            time.sleep(state.delay)
            self.send_response(state.status)
            self.end_headers()
            self.wfile.write(b"ok")

        def log_message(self, format: str, *args: object) -> None:
            pass

    class QuietServer(ThreadingHTTPServer):
        def handle_error(self, request: object, client_address: object) -> None:
            pass  # The client of the timeout test has gone: the late answer fails.

    server = QuietServer(("127.0.0.1", 0), Handler)
    server.daemon_threads = True
    state.url = f"http://127.0.0.1:{server.server_port}{SECRET_PATH}"
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield state
    server.shutdown()
    server.server_close()


def test_notifier_is_a_team_notifier(webhook: Webhook) -> None:
    notifier: TeamNotifier = SlackWebhookNotifier(webhook.url)

    assert notifier


def test_posts_the_text_as_json(webhook: Webhook) -> None:
    SlackWebhookNotifier(webhook.url).notify("New request on example-signup (newsletter: yes)")

    assert webhook.posts == [
        ("application/json", {"text": "New request on example-signup (newsletter: yes)"})
    ]


def test_refused_post_names_the_status_only(webhook: Webhook) -> None:
    webhook.status = 404

    with pytest.raises(NotificationNotSent) as raised:
        SlackWebhookNotifier(webhook.url).notify("hello")

    assert str(raised.value) == "notification refused: http 404"


def test_slow_service_times_out(webhook: Webhook) -> None:
    webhook.delay = 1.0

    with pytest.raises(NotificationNotSent) as raised:
        SlackWebhookNotifier(webhook.url, timeout=0.2).notify("hello")

    assert str(raised.value) == "notification timeout"


def test_closed_port_is_unreachable() -> None:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    url = f"http://127.0.0.1:{port}{SECRET_PATH}"

    with pytest.raises(NotificationNotSent) as raised:
        SlackWebhookNotifier(url).notify("hello")

    assert str(raised.value) == "notification unreachable"
    assert raised.value.__cause__ is None


def test_malformed_answer_is_unreachable() -> None:
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        port = listener.getsockname()[1]

        def answer_garbage() -> None:
            connection, _ = listener.accept()
            with connection:
                connection.recv(65536)
                connection.sendall(b"not http at all\r\n\r\n")

        thread = threading.Thread(target=answer_garbage, daemon=True)
        thread.start()
        with pytest.raises(NotificationNotSent) as raised:
            SlackWebhookNotifier(f"http://127.0.0.1:{port}{SECRET_PATH}").notify("hello")
        thread.join()

    assert str(raised.value) == "notification unreachable"


def test_url_is_not_in_repr(webhook: Webhook) -> None:
    assert "secret-token" not in repr(SlackWebhookNotifier(webhook.url))
