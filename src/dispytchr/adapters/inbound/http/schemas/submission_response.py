from uuid import UUID

from pydantic import BaseModel


class SubmissionResponse(BaseModel):
    request_id: UUID
