import asyncio
from ipaddress import ip_network

from starlette.requests import Request
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from dispytchr.adapters.inbound.http.protection import (
    BodySizeLimitMiddleware,
    SlidingWindowRateLimiter,
    client_ip,
)
from dispytchr.domain.model.source import RateLimit

LIMIT = RateLimit(max_requests=2, window_seconds=10)


class FakeTime:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


def test_limiter_refuses_over_the_limit_and_says_how_long_to_wait() -> None:
    time = FakeTime()
    limiter = SlidingWindowRateLimiter(clock=time)

    assert limiter.hit("k", LIMIT) is None
    time.now += 3
    assert limiter.hit("k", LIMIT) is None
    time.now += 1
    assert limiter.hit("k", LIMIT) == 6


def test_limiter_window_slides() -> None:
    time = FakeTime()
    limiter = SlidingWindowRateLimiter(clock=time)
    limiter.hit("k", LIMIT)
    time.now += 5
    limiter.hit("k", LIMIT)

    time.now += 5  # first hit leaves the window
    assert limiter.hit("k", LIMIT) is None
    assert limiter.hit("k", LIMIT) == 5


def test_refused_hits_are_not_counted() -> None:
    time = FakeTime()
    limiter = SlidingWindowRateLimiter(clock=time)
    for _ in range(2):
        limiter.hit("k", LIMIT)
    for _ in range(10):
        limiter.hit("k", LIMIT)

    time.now += 10
    assert limiter.hit("k", LIMIT) is None


def test_keys_are_independent() -> None:
    limiter = SlidingWindowRateLimiter(clock=FakeTime())
    for _ in range(2):
        limiter.hit(("example-signup", "1.1.1.1"), LIMIT)

    assert limiter.hit(("example-signup", "2.2.2.2"), LIMIT) is None
    assert limiter.hit(("other", "1.1.1.1"), LIMIT) is None


def test_stale_keys_are_swept() -> None:
    time = FakeTime()
    limiter = SlidingWindowRateLimiter(clock=time)
    limiter.hit("old", LIMIT)
    time.now += 60

    for n in range(SlidingWindowRateLimiter._SWEEP_EVERY):
        limiter.hit(n, LIMIT)

    assert "old" not in limiter._hits


def request_from(peer: str, forwarded: str | None = None) -> Request:
    headers = [(b"x-forwarded-for", forwarded.encode())] if forwarded else []
    return Request({"type": "http", "client": (peer, 1234), "headers": headers})


PROXY = (ip_network("10.0.0.0/8"),)


def test_client_ip_is_the_peer_without_trusted_proxy() -> None:
    assert client_ip(request_from("203.0.113.1", "198.51.100.1"), ()) == "203.0.113.1"


def test_forwarded_header_from_untrusted_peer_is_ignored() -> None:
    assert client_ip(request_from("203.0.113.1", "198.51.100.1"), PROXY) == "203.0.113.1"


def test_client_ip_from_trusted_proxy() -> None:
    assert client_ip(request_from("10.0.0.2", "198.51.100.1"), PROXY) == "198.51.100.1"


def test_spoofed_hops_left_of_the_proxy_are_ignored() -> None:
    request = request_from("10.0.0.2", "1.2.3.4, 198.51.100.1, 10.0.0.3")

    assert client_ip(request, PROXY) == "198.51.100.1"


def test_trusted_proxy_without_header_returns_the_peer() -> None:
    assert client_ip(request_from("10.0.0.2"), PROXY) == "10.0.0.2"


def _run_middleware(messages: list[Message], app: ASGIApp) -> list[Message]:
    incoming = iter(messages)
    sent: list[Message] = []

    async def receive() -> Message:
        return next(incoming)

    async def send(message: Message) -> None:
        sent.append(message)

    middleware = BodySizeLimitMiddleware(app, max_bytes=10, path_prefix="/sources/")
    scope = {"type": "http", "path": "/sources/x/requests", "headers": []}
    asyncio.run(middleware(scope, receive, send))
    return sent


def test_client_disconnect_while_reading_the_body_stops_without_calling_the_app() -> None:
    called = False

    async def app(scope: Scope, receive: Receive, send: Send) -> None:
        nonlocal called
        called = True

    sent = _run_middleware([{"type": "http.disconnect"}], app)

    assert not called
    assert sent == []


def test_app_reads_the_buffered_body_then_the_original_stream() -> None:
    received: list[Message] = []

    async def app(scope: Scope, receive: Receive, send: Send) -> None:
        received.append(await receive())
        received.append(await receive())

    _run_middleware(
        [
            {"type": "http.request", "body": b"abc", "more_body": False},
            {"type": "http.disconnect"},
        ],
        app,
    )

    assert received == [
        {"type": "http.request", "body": b"abc", "more_body": False},
        {"type": "http.disconnect"},
    ]
