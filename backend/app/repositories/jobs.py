import uuid
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import CursorResult, and_, func, or_, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Job, JobStatus


class JobRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def add(
        self,
        *,
        user_id: uuid.UUID,
        kind: str,
        payload: dict[str, Any],
        dedupe_key: str | None,
        max_attempts: int,
        priority: int = 0,
    ) -> uuid.UUID:
        """Add a job. With a dedupe key that is already used, return the existing job."""
        added: uuid.UUID | None = await self._session.scalar(
            insert(Job)
            .values(
                user_id=user_id,
                kind=kind,
                payload=payload,
                dedupe_key=dedupe_key,
                max_attempts=max_attempts,
                priority=priority,
            )
            .on_conflict_do_nothing(index_elements=["kind", "dedupe_key"])
            .returning(Job.id)
        )
        if added is not None:
            return added
        existing = await self._session.scalars(
            select(Job.id).where(Job.kind == kind, Job.dedupe_key == dedupe_key)
        )
        return existing.one()

    async def get(self, job_id: uuid.UUID, user_id: uuid.UUID) -> Job | None:
        found: Job | None = await self._session.scalar(
            select(Job).where(Job.id == job_id, Job.user_id == user_id)
        )
        return found

    async def exists(self, kind: str, dedupe_key: str) -> bool:
        found = await self._session.scalar(
            select(Job.id).where(Job.kind == kind, Job.dedupe_key == dedupe_key)
        )
        return found is not None

    async def find_active(self, kind: str, payload: dict[str, Any]) -> uuid.UUID | None:
        found: uuid.UUID | None = await self._session.scalar(
            select(Job.id)
            .where(
                Job.kind == kind,
                Job.payload.contains(payload),
                Job.status.in_([JobStatus.QUEUED, JobStatus.RUNNING]),
            )
            .limit(1)
        )
        return found

    async def last_error(
        self, kind: str, user_id: uuid.UUID, payload: dict[str, Any]
    ) -> str | None:
        """Why the newest job of this kind has not worked. None when it has."""
        error: str | None = await self._session.scalar(
            select(Job.last_error)
            .where(Job.kind == kind, Job.user_id == user_id, Job.payload.contains(payload))
            .order_by(Job.created_at.desc())
            .limit(1)
        )
        return error

    async def run_now(self, job_id: uuid.UUID, priority: int) -> None:
        await self._session.execute(
            update(Job)
            .where(Job.id == job_id, Job.status == JobStatus.QUEUED)
            .values(run_at=func.now(), priority=priority)
        )

    async def restart(self, kind: str, user_id: uuid.UUID) -> None:
        """Run waiting jobs now, and give those that ran out of attempts a new start."""
        await self._session.execute(
            update(Job)
            .where(
                Job.kind == kind,
                Job.user_id == user_id,
                Job.status.in_([JobStatus.DEAD, JobStatus.QUEUED]),
            )
            .values(status=JobStatus.QUEUED, attempts=0, run_at=func.now())
        )

    async def run_again(self, kind: str, dedupe_key: str, run_at: datetime) -> None:
        """Give a finished job a new start."""
        await self._session.execute(
            update(Job)
            .where(
                Job.kind == kind,
                Job.dedupe_key == dedupe_key,
                Job.status.in_([JobStatus.DONE, JobStatus.DEAD]),
            )
            .values(status=JobStatus.QUEUED, attempts=0, run_at=run_at)
        )

    async def claim(self, worker_id: uuid.UUID, lease: timedelta) -> Job | None:
        """Take the next due job, or one whose worker stopped renewing its lease."""
        due = (
            select(Job.id)
            .where(
                or_(
                    and_(Job.status == JobStatus.QUEUED, Job.run_at <= func.now()),
                    and_(
                        Job.status == JobStatus.RUNNING,
                        Job.locked_until < func.now(),
                        Job.attempts < Job.max_attempts,
                    ),
                )
            )
            .order_by(Job.priority.desc(), Job.run_at)
            .limit(1)
            .with_for_update(skip_locked=True)
            .scalar_subquery()
        )
        claimed: Job | None = await self._session.scalar(
            update(Job)
            .where(Job.id == due)
            .values(
                status=JobStatus.RUNNING,
                attempts=Job.attempts + 1,
                locked_by=worker_id,
                locked_until=func.now() + lease,
            )
            .returning(Job)
        )
        return claimed

    async def renew(self, job: Job, lease: timedelta) -> bool:
        return await self._update_owned(job, locked_until=func.now() + lease)

    async def finish(self, job: Job) -> bool:
        return await self._release(job, status=JobStatus.DONE, last_error=None)

    async def bury(self, job: Job, error: str) -> bool:
        return await self._release(job, status=JobStatus.DEAD, last_error=error)

    async def reschedule(
        self, job: Job, delay: timedelta, error: str, *, count_attempt: bool
    ) -> bool:
        return await self._release(
            job,
            status=JobStatus.QUEUED,
            run_at=func.now() + delay,
            attempts=job.attempts if count_attempt else job.attempts - 1,
            last_error=error,
        )

    async def bury_abandoned(self) -> int:
        """Jobs whose worker vanished on their last attempt."""
        result = await self._session.execute(
            update(Job)
            .where(
                Job.status == JobStatus.RUNNING,
                Job.locked_until < func.now(),
                Job.attempts >= Job.max_attempts,
            )
            .values(
                status=JobStatus.DEAD,
                last_error="worker_lost",
                locked_by=None,
                locked_until=None,
            )
        )
        assert isinstance(result, CursorResult)  # noqa: S101
        return result.rowcount

    async def _release(self, job: Job, **values: Any) -> bool:
        return await self._update_owned(job, locked_by=None, locked_until=None, **values)

    async def _update_owned(self, job: Job, **values: Any) -> bool:
        """Change a job only while this claim still holds it. A newer claim wins."""
        result = await self._session.execute(
            update(Job)
            .where(
                Job.id == job.id,
                Job.status == JobStatus.RUNNING,
                Job.locked_by == job.locked_by,
                Job.attempts == job.attempts,
            )
            .values(**values)
            .execution_options(synchronize_session=False)
        )
        assert isinstance(result, CursorResult)  # noqa: S101
        return result.rowcount == 1
