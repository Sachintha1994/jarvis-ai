from http import HTTPStatus

from fastapi import APIRouter, Response

from app.api.dependencies import HealthServiceDep
from app.schemas.health import HealthResponse, LivenessResponse

router = APIRouter(tags=["health"])


@router.get(
    "/ready",
    responses={HTTPStatus.SERVICE_UNAVAILABLE: {"model": HealthResponse}},
    summary="The same as /health",
)
@router.get(
    "/health",
    responses={HTTPStatus.SERVICE_UNAVAILABLE: {"model": HealthResponse}},
    summary="Is the application ready to serve requests?",
)
async def health(service: HealthServiceDep, response: Response) -> HealthResponse:
    if await service.database_is_reachable():
        return HealthResponse(status="ok", database="ok")
    response.status_code = HTTPStatus.SERVICE_UNAVAILABLE
    return HealthResponse(status="unavailable", database="unavailable")


@router.get("/health/live", summary="Is the process running?")
async def live() -> LivenessResponse:
    return LivenessResponse()
