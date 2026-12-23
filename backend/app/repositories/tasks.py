import uuid
from collections.abc import Sequence
from datetime import datetime
from typing import Any

from sqlalchemy import case, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import OPEN_TASKS, Task, TaskPriority


class TaskRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def add_once(self, **values: Any) -> None:
        """Add a task unless one with the same dedupe key exists."""
        await self._session.execute(
            insert(Task)
            .values(**values)
            .on_conflict_do_nothing(index_elements=["user_id", "dedupe_key"])
        )

    async def get(self, task_id: uuid.UUID, user_id: uuid.UUID) -> Task | None:
        found: Task | None = await self._session.scalar(
            select(Task).where(Task.id == task_id, Task.user_id == user_id).with_for_update()
        )
        return found

    async def open(self, user_id: uuid.UUID, limit: int) -> Sequence[Task]:
        """The next one due first, then those without a date by priority."""
        rank = case(
            (Task.priority == TaskPriority.HIGH, 0),
            (Task.priority == TaskPriority.MEDIUM, 1),
            else_=2,
        )
        query = (
            select(Task)
            .where(Task.user_id == user_id, Task.status.in_(OPEN_TASKS))
            .order_by(Task.due_at.nulls_last(), rank, Task.created_at.desc(), Task.id)
        )
        return (await self._session.scalars(query.limit(limit))).all()

    async def due_between(
        self, user_id: uuid.UUID, start: datetime, end: datetime
    ) -> Sequence[Task]:
        found = await self._session.scalars(
            select(Task)
            .where(
                Task.user_id == user_id,
                Task.status.in_(OPEN_TASKS),
                Task.due_at.between(start, end),
            )
            # Tasks from one email are created at the same moment. The key has their number.
            .order_by(Task.due_at, Task.created_at, Task.dedupe_key, Task.id)
        )
        return found.all()

    async def closed(self, user_id: uuid.UUID, limit: int) -> Sequence[Task]:
        query = (
            select(Task)
            .where(Task.user_id == user_id, Task.status.not_in(OPEN_TASKS))
            .order_by(Task.updated_at.desc(), Task.id)
        )
        return (await self._session.scalars(query.limit(limit))).all()

    async def count_open(self, user_id: uuid.UUID) -> int:
        count = await self._session.scalar(
            select(func.count()).where(Task.user_id == user_id, Task.status.in_(OPEN_TASKS))
        )
        return count or 0
