import uuid

from fastapi import APIRouter

from app.api.dependencies import CurrentUserId, SessionDep
from app.schemas.job import JobResponse
from app.services.jobs import JobService

router = APIRouter(prefix="/jobs", tags=["jobs"])


@router.get("/{job_id}")
async def get_job(job_id: uuid.UUID, session: SessionDep, user_id: CurrentUserId) -> JobResponse:
    return JobResponse.model_validate(await JobService(session).get(job_id, user_id))
