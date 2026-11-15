import contextlib
import logging
import traceback
from http import HTTPStatus

from opentelemetry.trace import Status, StatusCode, get_current_span
from starlette.responses import PlainTextResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

_logger = logging.getLogger(__name__)

END_OF_BODY: Message = {"type": "http.response.body", "body": b"", "more_body": False}


class UnhandledErrorMiddleware:
    """Answer `500 Internal Server Error` to an unexpected error, and log it without its message.

    The message can quote stored data, such as a database error that repeats an email, so
    only the exception type and its frames are logged. The error is not raised again: the
    server would log it with its message.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        started = ended = False

        async def tracking_send(message: Message) -> None:
            nonlocal started, ended
            if message["type"] == "http.response.start":
                started = True
            elif message["type"] == "http.response.body" and not message.get("more_body"):
                ended = True
            await send(message)

        try:
            await self.app(scope, receive, tracking_send)
        except Exception as error:
            self._log(error)
            if not started:
                response = PlainTextResponse(
                    HTTPStatus.INTERNAL_SERVER_ERROR.phrase,
                    status_code=HTTPStatus.INTERNAL_SERVER_ERROR,
                )
                await response(scope, receive, send)
                return
            # The status line is already sent: mark the request span instead, and end the
            # body so the client does not wait for the rest.
            get_current_span().set_status(Status(StatusCode.ERROR))
            if not ended:
                # A broken connection (the client left) cannot be answered anyway.
                with contextlib.suppress(OSError):
                    await send(END_OF_BODY)

    @staticmethod
    def _log(error: Exception) -> None:
        _logger.error(
            "unhandled error",
            extra={
                "exception.type": type(error).__name__,
                "exception.stacktrace": "".join(traceback.format_tb(error.__traceback__)),
            },
        )
