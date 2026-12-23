"""Tasks from the owner, from mail and from the assistant."""

import uuid
from collections.abc import Sequence
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any
from zoneinfo import ZoneInfo

from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError, NotFoundError, PermanentJobError
from app.models import OPEN_TASKS, Priority, Task, TaskPriority, TaskSource, TaskStatus, User
from app.repositories.tasks import TaskRepository
from app.services.actions import Action
from app.services.audit import Actor, record_audit

PRIORITY_OF_MAIL = {
    Priority.URGENT: TaskPriority.HIGH,
    Priority.IMPORTANT: TaskPriority.MEDIUM,
    Priority.NORMAL: TaskPriority.LOW,
}


class View(StrEnum):
    OPEN = "open"
    DONE = "done"


class TaskMissingError(PermanentJobError):
    code = "task_missing"


class TaskService:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session
        self._tasks = TaskRepository(session)

    async def list(self, user_id: uuid.UUID, view: View, limit: int) -> Sequence[Task]:
        found = self._tasks.open if view is View.OPEN else self._tasks.closed
        return await found(user_id, limit)

    async def create(self, user_id: uuid.UUID, values: dict[str, Any]) -> Task:
        task = Task(user_id=user_id, **await self._with_zone(user_id, values))
        self._session.add(task)
        await self._session.commit()
        await self._session.refresh(task)
        return task

    async def update(self, task_id: uuid.UUID, user_id: uuid.UUID, changes: dict[str, Any]) -> Task:
        task = await self._get(task_id, user_id)
        for name, value in (await self._with_zone(user_id, changes)).items():
            setattr(task, name, value)
        if "status" in changes:
            finish(task, TaskStatus(changes["status"]))
        await self._session.commit()
        await self._session.refresh(task)
        return task

    async def delete(self, task_id: uuid.UUID, user_id: uuid.UUID) -> None:
        await self._session.delete(await self._get(task_id, user_id))
        record_audit(
            self._session,
            user_id=user_id,
            actor=Actor.OWNER,
            action="task.deleted",
            entity_type="task",
            entity_id=task_id,
        )
        await self._session.commit()

    async def _get(self, task_id: uuid.UUID, user_id: uuid.UUID) -> Task:
        task = await self._tasks.get(task_id, user_id)
        if task is None:
            raise NotFoundError("Task not found")
        return task

    async def _with_zone(self, user_id: uuid.UUID, values: dict[str, Any]) -> dict[str, Any]:
        owner = await self._session.get_one(User, user_id)
        return {
            name: to_utc(value, owner.timezone) if isinstance(value, datetime) else value
            for name, value in values.items()
        }


def to_utc(value: datetime, timezone: str) -> datetime:
    try:
        return (value if value.tzinfo else value.replace(tzinfo=ZoneInfo(timezone))).astimezone(UTC)
    except OverflowError:
        raise AppError("The date is not valid") from None


def finish(task: Task, status: TaskStatus) -> None:
    task.status = status
    task.completed_at = datetime.now(UTC) if status is TaskStatus.COMPLETED else None
    if status not in OPEN_TASKS:
        task.remind_at = None


async def add_tasks_from_mail(
    session: AsyncSession,
    user_id: uuid.UUID,
    email_id: uuid.UUID,
    items: Sequence[str],
    priority: Priority,
    due_at: datetime | None,
) -> None:
    """In the transaction that saves the summary. Safe to repeat."""
    for number, title in enumerate(items):
        await TaskRepository(session).add_once(
            user_id=user_id,
            title=title,
            priority=PRIORITY_OF_MAIL.get(priority, TaskPriority.LOW),
            due_at=due_at,
            source=TaskSource.EMAIL,
            source_email_id=email_id,
            dedupe_key=f"email:{email_id}:{number}",
        )


# What the assistant may do after the owner approves


class NewTask(BaseModel):
    title: str = Field(min_length=1, max_length=300)
    due_at: datetime | None = None


class FinishedTask(BaseModel):
    task_id: uuid.UUID
    # Shown on the approval
    title: str


async def _create(session: AsyncSession, user_id: uuid.UUID, payload: NewTask) -> None:
    session.add(
        Task(
            user_id=user_id,
            title=payload.title,
            due_at=payload.due_at,
            source=TaskSource.ASSISTANT,
        )
    )


async def _complete(session: AsyncSession, user_id: uuid.UUID, payload: FinishedTask) -> None:
    task = await TaskRepository(session).get(payload.task_id, user_id)
    if task is None:
        raise TaskMissingError
    finish(task, TaskStatus.COMPLETED)


CREATE_TASK = Action("CREATE_TASK", NewTask, _create)
COMPLETE_TASK = Action("COMPLETE_TASK", FinishedTask, _complete)
