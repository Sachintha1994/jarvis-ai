import uuid
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import NotFoundError
from app.models import Job
from app.repositories.jobs import JobRepository


async def enqueue(
    session: AsyncSession,
    *,
    user_id: uuid.UUID,
    kind: str,
    payload: dict[str, Any],
    dedupe_key: str | None = None,
    max_attempts: int = 5,
    priority: int = 0,
) -> uuid.UUID:
    """Add a job to the caller's transaction, so it exists only if the change is saved.

    `payload` holds record IDs and options, never message content.
    """
    return await JobRepository(session).add(
        user_id=user_id,
        kind=kind,
        payload=payload,
        dedupe_key=dedupe_key,
        max_attempts=max_attempts,
        priority=priority,
    )


class JobService:
    def __init__(self, session: AsyncSession) -> None:
        self._jobs = JobRepository(session)

    async def get(self, job_id: uuid.UUID, user_id: uuid.UUID) -> Job:
        job = await self._jobs.get(job_id, user_id)
        if job is None:
            raise NotFoundError("Job not found")
        return job
