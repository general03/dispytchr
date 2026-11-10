"""Protections of the public HTTP entry point: body size, client IP, rate limiting."""

import math
import threading
import time
from collections import deque
from collections.abc import Callable, Hashable
from http import HTTPStatus
from ipaddress import ip_address

from fastapi import Request
from fastapi.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from dispytchr.adapters.inbound.http.schemas.error_response import ErrorResponse
from dispytchr.adapters.inbound.http.settings import Network
from dispytchr.domain.model.source import RateLimit


class BodySizeLimitMiddleware:
    """Answer 413 when a request body under `path_prefix` exceeds `max_bytes`.

    The body is buffered (at most `max_bytes`) and replayed to the application, so an
    oversized chunked body is refused without being read entirely.
    """

    def __init__(self, app: ASGIApp, max_bytes: int, path_prefix: str) -> None:
        self.app = app
        self.max_bytes = max_bytes
        self.path_prefix = path_prefix

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or not scope["path"].startswith(self.path_prefix):
            await self.app(scope, receive, send)
            return

        declared = dict(scope["headers"]).get(b"content-length")
        if declared is not None and declared.isdigit() and int(declared) > self.max_bytes:
            await self._too_large(scope, receive, send)
            return

        body = bytearray()
        while True:
            message = await receive()
            if message["type"] == "http.disconnect":
                return
            body += message.get("body", b"")
            if len(body) > self.max_bytes:
                await self._too_large(scope, receive, send)
                return
            if not message.get("more_body", False):
                break

        replayed = False

        async def replay() -> Message:
            nonlocal replayed
            if replayed:
                return await receive()
            replayed = True
            return {"type": "http.request", "body": bytes(body), "more_body": False}

        await self.app(scope, replay, send)

    async def _too_large(self, scope: Scope, receive: Receive, send: Send) -> None:
        response = JSONResponse(
            status_code=HTTPStatus.REQUEST_ENTITY_TOO_LARGE,
            content=ErrorResponse(
                detail=f"request body larger than {self.max_bytes} bytes"
            ).model_dump(),
        )
        await response(scope, receive, send)


def client_ip(request: Request, trusted_proxies: tuple[Network, ...]) -> str:
    """IP of the client: the socket peer, or the first untrusted hop of `X-Forwarded-For`
    (read from the right) when the peer is a trusted proxy."""
    peer = request.client.host if request.client else ""
    if not _is_trusted(peer, trusted_proxies):
        return peer
    hops = [
        hop.strip()
        for header in request.headers.getlist("x-forwarded-for")
        for hop in header.split(",")
        if hop.strip()
    ]
    for hop in reversed(hops):
        if not _is_trusted(hop, trusted_proxies):
            return hop
    return hops[0] if hops else peer


def _is_trusted(address: str, trusted_proxies: tuple[Network, ...]) -> bool:
    try:
        parsed = ip_address(address)
    except ValueError:
        return False
    return any(parsed in network for network in trusted_proxies)


class SlidingWindowRateLimiter:
    """In-memory sliding window per key. Per process: run a single worker."""

    _SWEEP_EVERY = 1000

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._hits: dict[Hashable, deque[float]] = {}
        self._longest_window = 0
        self._calls = 0
        self._lock = threading.Lock()

    def hit(self, key: Hashable, limit: RateLimit) -> int | None:
        """Record a hit and return None, or return the seconds to wait if over the limit."""
        now = self._clock()
        with self._lock:
            self._longest_window = max(self._longest_window, limit.window_seconds)
            self._calls += 1
            if self._calls % self._SWEEP_EVERY == 0:
                self._sweep(now)

            window = self._hits.setdefault(key, deque())
            while window and window[0] <= now - limit.window_seconds:
                window.popleft()
            if len(window) >= limit.max_requests:
                return max(1, math.ceil(window[0] + limit.window_seconds - now))
            window.append(now)
            return None

    def _sweep(self, now: float) -> None:
        stale = [
            key
            for key, window in self._hits.items()
            if not window or window[-1] <= now - self._longest_window
        ]
        for key in stale:
            del self._hits[key]
