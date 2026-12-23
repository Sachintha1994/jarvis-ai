import uuid
from datetime import datetime
from enum import StrEnum

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, RecordMixin


class Importance(StrEnum):
    HIGH = "HIGH"
    NORMAL = "NORMAL"
    LOW = "LOW"


class ImportanceSource(StrEnum):
    OWNER = "OWNER"
    INFERRED = "INFERRED"


class Contact(RecordMixin, Base):
    __tablename__ = "contacts"
    __table_args__ = (
        CheckConstraint("importance IN ('HIGH', 'NORMAL', 'LOW')", name="importance"),
        CheckConstraint("importance_source IN ('OWNER', 'INFERRED')", name="importance_source"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), index=True)
    display_name: Mapped[str] = mapped_column(Text)
    importance: Mapped[str] = mapped_column(Text, server_default=Importance.NORMAL.value)
    importance_source: Mapped[str] = mapped_column(
        Text, server_default=ImportanceSource.INFERRED.value
    )
    notes: Mapped[str | None] = mapped_column(Text)


class EmailAddress(RecordMixin, Base):
    """Addresses are stored in lower case."""

    __tablename__ = "email_addresses"
    __table_args__ = (
        UniqueConstraint("user_id", "address"),
        CheckConstraint(
            "rule_priority IN ('URGENT', 'IMPORTANT', 'NORMAL', 'SPAM')",
            name="rule_priority",
        ),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    contact_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("contacts.id"), index=True)
    address: Mapped[str] = mapped_column(Text)
    display_name: Mapped[str] = mapped_column(Text)
    # The owner's rule for all mail from here. It wins over the model's judgement, and the
    # owner's choice for a single email wins over it.
    rule_priority: Mapped[str | None] = mapped_column(Text)
    rule_set_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
