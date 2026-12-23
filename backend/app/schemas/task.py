import uuid
from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from app.models import TaskPriority, TaskSource, TaskStatus

Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]
Notes = Annotated[str, StringConstraints(strip_whitespace=True, max_length=4000)]


class TaskCreate(BaseModel):
    """A time without an offset is in the owner's timezone."""

    model_config = ConfigDict(extra="forbid")

    title: Title
    notes: Notes | None = None
    priority: TaskPriority = TaskPriority.MEDIUM
    due_at: datetime | None = None
    remind_at: datetime | None = None


class TaskUpdate(BaseModel):
    """Only the fields that are sent change. Null clears a date or the notes."""

    model_config = ConfigDict(extra="forbid")

    title: Title = Field(default="")
    notes: Notes | None = None
    priority: TaskPriority = TaskPriority.MEDIUM
    status: TaskStatus = TaskStatus.PENDING
    due_at: datetime | None = None
    remind_at: datetime | None = None


class TaskResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    title: str
    notes: str | None
    status: TaskStatus
    priority: TaskPriority
    due_at: datetime | None
    remind_at: datetime | None
    source: TaskSource
    source_email_id: uuid.UUID | None
    completed_at: datetime | None
    created_at: datetime


class TaskList(BaseModel):
    items: list[TaskResponse]
