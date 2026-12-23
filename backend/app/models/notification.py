import uuid
from datetime import date, datetime
from enum import StrEnum

from sqlalchemy import CheckConstraint, Date, DateTime, ForeignKey, Integer, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, RecordMixin


class DeliveryStatus(StrEnum):
    SENDING = "SENDING"
    SENT = "SENT"
    FAILED = "FAILED"
    # The connection broke after the message left. It is never sent again.
    UNCERTAIN = "UNCERTAIN"


class NotificationLog(RecordMixin, Base):
    """One briefing to one address on one day. The unique key stops a second copy."""

    __tablename__ = "notification_logs"
    __table_args__ = (
        UniqueConstraint("user_id", "kind", "channel", "day"),
        CheckConstraint("kind = 'BRIEFING'", name="kind"),
        CheckConstraint("channel = 'EMAIL'", name="channel"),
        CheckConstraint("status IN ('SENDING', 'SENT', 'FAILED', 'UNCERTAIN')", name="status"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    kind: Mapped[str] = mapped_column(Text)
    channel: Mapped[str] = mapped_column(Text)
    # In the owner's timezone
    day: Mapped[date] = mapped_column(Date)
    recipient: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text)
    attempts: Mapped[int] = mapped_column(Integer)
    # A code, never message text
    error: Mapped[str | None] = mapped_column(Text)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
