from uuid import UUID

from pydantic import BaseModel


class SubmissionFailedResponse(BaseModel):
    detail: str
    request_id: UUID
    """The request is stored: a new submission retries its actions."""
