import uuid
from datetime import datetime
from enum import StrEnum

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, RecordMixin


class TaskStatus(StrEnum):
    PENDING = "PENDING"
    IN_PROGRESS = "IN_PROGRESS"
    COMPLETED = "COMPLETED"
    CANCELLED = "CANCELLED"


class TaskPriority(StrEnum):
    HIGH = "HIGH"
    MEDIUM = "MEDIUM"
    LOW = "LOW"


class TaskSource(StrEnum):
    MANUAL = "MANUAL"
    EMAIL = "EMAIL"
    ASSISTANT = "ASSISTANT"


OPEN_TASKS = (TaskStatus.PENDING, TaskStatus.IN_PROGRESS)


class Task(RecordMixin, Base):
    __tablename__ = "tasks"
    __table_args__ = (
        # Reading the same mail twice does not add its tasks twice
        UniqueConstraint("user_id", "dedupe_key"),
        Index("ix_tasks_user_status_due", "user_id", "status", "due_at"),
        CheckConstraint(
            "status IN ('PENDING', 'IN_PROGRESS', 'COMPLETED', 'CANCELLED')", name="status"
        ),
        CheckConstraint("priority IN ('HIGH', 'MEDIUM', 'LOW')", name="priority"),
        CheckConstraint("source IN ('MANUAL', 'EMAIL', 'ASSISTANT')", name="source"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    title: Mapped[str] = mapped_column(Text)
    notes: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text, server_default=TaskStatus.PENDING.value)
    priority: Mapped[str] = mapped_column(Text, server_default=TaskPriority.MEDIUM.value)
    due_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Shown in Jarvis from this moment until the owner dismisses it, which clears it
    remind_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    source: Mapped[str] = mapped_column(Text, server_default=TaskSource.MANUAL.value)
    source_email_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("emails.id"), index=True)
    dedupe_key: Mapped[str | None] = mapped_column(Text)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
