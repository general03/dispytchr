from fastapi import APIRouter

import dispytchr
from dispytchr.adapters.inbound.http.schemas.health_response import HealthResponse

health_router = APIRouter(tags=["health"])


@health_router.get("/health")
async def health() -> HealthResponse:
    return HealthResponse(status="ok", version=dispytchr.__version__)
