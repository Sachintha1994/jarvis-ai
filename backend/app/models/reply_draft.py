import uuid
from enum import StrEnum

from sqlalchemy import CheckConstraint, ForeignKey, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, RecordMixin


class DraftStatus(StrEnum):
    WAITING = "WAITING"
    READY = "READY"
    FAILED = "FAILED"


class ReplyDraft(RecordMixin, Base):
    """The latest draft for an email. The owner copies it. Jarvis has no way to send it."""

    __tablename__ = "reply_drafts"
    __table_args__ = (
        CheckConstraint("status IN ('WAITING', 'READY', 'FAILED')", name="status"),
        CheckConstraint("(status = 'READY') = (text IS NOT NULL)", name="text_when_ready"),
    )

    email_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("emails.id", ondelete="CASCADE"), unique=True
    )
    # Changes with each request, so work on an older one is recognised and dropped
    request_id: Mapped[uuid.UUID] = mapped_column(unique=True)
    status: Mapped[str] = mapped_column(Text, server_default=DraftStatus.WAITING.value)
    # What the owner wants to say. Empty when they left it to the model.
    wish: Mapped[str | None] = mapped_column(Text)
    text: Mapped[str | None] = mapped_column(Text)
    model: Mapped[str | None] = mapped_column(Text)
    prompt_version: Mapped[str | None] = mapped_column(Text)
