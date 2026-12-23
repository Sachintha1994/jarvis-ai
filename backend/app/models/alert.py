import uuid
from datetime import datetime
from enum import StrEnum

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, Text, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, RecordMixin


class AlertKind(StrEnum):
    URGENT = "URGENT"
    DEADLINE = "DEADLINE"


class Alert(RecordMixin, Base):
    """Something to show once as a notification on the owner's computer. It holds no text,
    only what it is about."""

    __tablename__ = "alerts"
    __table_args__ = (
        UniqueConstraint("user_id", "dedupe_key"),
        Index("ix_alerts_waiting", "user_id", postgresql_where=text("shown_at IS NULL")),
        CheckConstraint("kind IN ('URGENT', 'DEADLINE')", name="kind"),
        CheckConstraint("num_nonnulls(email_id, task_id) = 1", name="one_subject"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    kind: Mapped[str] = mapped_column(Text)
    email_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("emails.id", ondelete="CASCADE"), index=True
    )
    task_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("tasks.id", ondelete="CASCADE"), index=True
    )
    # Of a deadline. When the owner moves it, this alert no longer applies.
    due_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    dedupe_key: Mapped[str] = mapped_column(Text)
    shown_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
