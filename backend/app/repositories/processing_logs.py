import uuid
from datetime import timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Job, ProcessingLog


class ProcessingLogRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    def add(self, **values: Any) -> None:
        self._session.add(ProcessingLog(**values))

    async def latest(self, user_id: uuid.UUID) -> ProcessingLog | None:
        found: ProcessingLog | None = await self._session.scalar(
            select(ProcessingLog)
            .join(Job, Job.id == ProcessingLog.job_id)
            .where(Job.user_id == user_id)
            .order_by(ProcessingLog.created_at.desc())
            .limit(1)
        )
        return found

    async def tokens_used(self, period: timedelta) -> int:
        total = await self._session.scalar(
            select(
                func.coalesce(
                    func.sum(
                        func.coalesce(ProcessingLog.input_tokens, 0)
                        + func.coalesce(ProcessingLog.output_tokens, 0)
                    ),
                    0,
                )
            ).where(ProcessingLog.created_at > func.now() - period)
        )
        return int(total or 0)
