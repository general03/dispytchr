from http import HTTPStatus

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from dispytchr.adapters.inbound.http.schemas.error_response import ErrorResponse
from dispytchr.domain.errors import DomainError, UnknownSource

DOMAIN_ERROR_STATUS = HTTPStatus.UNPROCESSABLE_ENTITY
DOMAIN_ERROR_STATUSES: dict[type[DomainError], HTTPStatus] = {
    UnknownSource: HTTPStatus.NOT_FOUND,
}


def status_for(exc: DomainError) -> HTTPStatus:
    for error_type in type(exc).__mro__:
        if error_type in DOMAIN_ERROR_STATUSES:
            return DOMAIN_ERROR_STATUSES[error_type]
    return DOMAIN_ERROR_STATUS


def _error_response(status: HTTPStatus, detail: str) -> JSONResponse:
    return JSONResponse(status_code=status, content=ErrorResponse(detail=detail).model_dump())


async def domain_error_handler(request: Request, exc: Exception) -> JSONResponse:
    if not isinstance(exc, DomainError):
        raise exc
    return _error_response(status_for(exc), str(exc))


async def validation_error_handler(request: Request, exc: Exception) -> JSONResponse:
    if not isinstance(exc, RequestValidationError):
        raise exc
    messages = [
        f"{'.'.join(str(part) for part in error['loc'][1:]) or 'body'}: {error['msg']}"
        for error in exc.errors()
    ]
    return _error_response(DOMAIN_ERROR_STATUS, "; ".join(messages) or "invalid request")


def register_exception_handlers(app: FastAPI) -> None:
    app.add_exception_handler(DomainError, domain_error_handler)
    app.add_exception_handler(RequestValidationError, validation_error_handler)
