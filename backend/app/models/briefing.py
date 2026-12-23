import uuid
from datetime import date
from typing import Any

from sqlalchemy import Date, ForeignKey, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, RecordMixin


class Briefing(RecordMixin, Base):
    __tablename__ = "daily_briefings"
    __table_args__ = (UniqueConstraint("user_id", "briefing_date"),)

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    briefing_date: Mapped[date] = mapped_column(Date)
    # Figures and lists as they were that morning. They come from the database, not the model.
    content: Mapped[dict[str, Any]] = mapped_column(JSONB)
    # The model's wording. Empty until it answers, and the briefing is complete without it.
    wording: Mapped[str | None] = mapped_column(Text)
    model: Mapped[str | None] = mapped_column(Text)
