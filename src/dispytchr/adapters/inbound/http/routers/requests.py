from http import HTTPStatus
from typing import Any

from fastapi import APIRouter

from dispytchr.adapters.inbound.http.dependencies import IdsDep, ProtectedSourceDep, UseCasesDep
from dispytchr.adapters.inbound.http.errors import SubmissionFailed
from dispytchr.adapters.inbound.http.schemas.error_response import ErrorResponse
from dispytchr.adapters.inbound.http.schemas.submission_failed_response import (
    SubmissionFailedResponse,
)
from dispytchr.adapters.inbound.http.schemas.submission_request import SubmissionRequest
from dispytchr.adapters.inbound.http.schemas.submission_response import SubmissionResponse
from dispytchr.adapters.inbound.http.settings import MAX_SUBMISSION_BYTES
from dispytchr.application.ports.inbound.capture_request import IncomingCustomerRequest

PREFIX = "/sources"

requests_router = APIRouter(prefix=PREFIX, tags=["requests"])


def _error(description: str) -> dict[str, Any]:
    return {"model": ErrorResponse, "description": description}


# `source_id` is read by `ProtectedSourceDep`, which ruff cannot see in another module.
@requests_router.post(
    "/{source_id}/requests",  # noqa: FAST003
    status_code=HTTPStatus.CREATED,
    summary="Submit a customer request",
    responses={
        HTTPStatus.FORBIDDEN: _error("Origin not allowed for this source"),
        HTTPStatus.NOT_FOUND: _error("Unknown source"),
        HTTPStatus.REQUEST_ENTITY_TOO_LARGE: _error(
            f"Body larger than {MAX_SUBMISSION_BYTES // 1024} KiB"
        ),
        HTTPStatus.UNPROCESSABLE_ENTITY: _error("Invalid body or email address"),
        HTTPStatus.TOO_MANY_REQUESTS: _error("Rate limit exceeded, see Retry-After"),
        HTTPStatus.SERVICE_UNAVAILABLE: {
            "model": SubmissionFailedResponse,
            "description": "Request stored, but an action failed (e.g. the email was not sent)",
        },
    },
)
def submit_request(
    body: SubmissionRequest,
    source: ProtectedSourceDep,
    use_cases: UseCasesDep,
    ids: IdsDep,
) -> SubmissionResponse:
    if body.website:
        # Honeypot filled: answer like a success so the bot learns nothing.
        return SubmissionResponse(request_id=ids.new_id())
    result = use_cases.capture_request.execute(
        IncomingCustomerRequest(
            source_id=source.id.value,
            email=body.email,
            newsletter_consent=body.newsletter_consent,
        )
    )
    if result.any_failed:
        raise SubmissionFailed(result.request_id.value)
    return SubmissionResponse(request_id=result.request_id.value)
