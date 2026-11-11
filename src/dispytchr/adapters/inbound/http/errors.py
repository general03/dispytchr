from collections.abc import Awaitable, Callable
from http import HTTPStatus
from typing import cast
from uuid import UUID

from fastapi import FastAPI, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.types import ExceptionHandler

from dispytchr.adapters.inbound.http.schemas.error_response import ErrorResponse
from dispytchr.adapters.inbound.http.schemas.submission_failed_response import (
    SubmissionFailedResponse,
)
from dispytchr.domain.errors import DomainError, UnknownSource

DOMAIN_ERROR_STATUS = HTTPStatus.UNPROCESSABLE_ENTITY
DOMAIN_ERROR_STATUSES: dict[type[DomainError], HTTPStatus] = {
    UnknownSource: HTTPStatus.NOT_FOUND,
}
SUBMISSION_FAILED_DETAIL = "request stored, but its follow-up actions failed: retry later"


class SubmissionFailed(Exception):
    """A submission was stored, but one of its actions failed: answered with a 503.

    Not a `DomainError`: nothing is wrong with the request, and the capture is kept.
    """

    def __init__(self, request_id: UUID) -> None:
        super().__init__(f"actions of request {request_id} failed")
        self.request_id = request_id


def status_for(exc: DomainError) -> HTTPStatus:
    for error_type in type(exc).__mro__:
        if error_type in DOMAIN_ERROR_STATUSES:
            return DOMAIN_ERROR_STATUSES[error_type]
    return DOMAIN_ERROR_STATUS


def _error_response(status: HTTPStatus, detail: str) -> JSONResponse:
    return JSONResponse(status_code=status, content=ErrorResponse(detail=detail).model_dump())


async def domain_error_handler(request: Request, exc: DomainError) -> JSONResponse:
    return _error_response(status_for(exc), str(exc))


async def submission_failed_handler(request: Request, exc: SubmissionFailed) -> JSONResponse:
    body = SubmissionFailedResponse(detail=SUBMISSION_FAILED_DETAIL, request_id=exc.request_id)
    return JSONResponse(
        status_code=HTTPStatus.SERVICE_UNAVAILABLE, content=body.model_dump(mode="json")
    )


async def validation_error_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
    messages = [
        f"{'.'.join(str(part) for part in error['loc'][1:]) or 'body'}: {error['msg']}"
        for error in exc.errors()
    ]
    return _error_response(DOMAIN_ERROR_STATUS, "; ".join(messages) or "invalid request")


def register_exception_handlers(app: FastAPI) -> None:
    _register(app, DomainError, domain_error_handler)
    _register(app, SubmissionFailed, submission_failed_handler)
    _register(app, RequestValidationError, validation_error_handler)


def _register[E: Exception](
    app: FastAPI, exc_class: type[E], handler: Callable[[Request, E], Awaitable[Response]]
) -> None:
    """Register a handler typed with the exception it handles, which Starlette cannot express.

    The cast is safe: Starlette calls the handler only with instances of `exc_class`.
    """
    app.add_exception_handler(exc_class, cast(ExceptionHandler, handler))
