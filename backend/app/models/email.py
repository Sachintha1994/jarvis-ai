import uuid
from datetime import datetime
from enum import StrEnum

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, RecordMixin


class Direction(StrEnum):
    INCOMING = "INCOMING"
    OUTGOING = "OUTGOING"


class ProcessingStatus(StrEnum):
    PENDING = "PENDING"
    ANALYSED = "ANALYSED"
    FAILED = "FAILED"
    # The owner's own messages. Kept to know who they write to and what they answered.
    NOT_NEEDED = "NOT_NEEDED"


class Priority(StrEnum):
    URGENT = "URGENT"
    IMPORTANT = "IMPORTANT"
    NORMAL = "NORMAL"
    SPAM = "SPAM"


# The `model` of summaries from the sample client. They say nothing about the mail.
SAMPLE_MODEL = "sample"


class Email(RecordMixin, Base):
    __tablename__ = "emails"
    __table_args__ = (
        UniqueConstraint("connected_account_id", "gmail_message_id"),
        Index("ix_emails_account_received", "connected_account_id", "received_at", "id"),
        Index("ix_emails_thread", "connected_account_id", "gmail_thread_id"),
        Index("ix_emails_recipients", "recipients", postgresql_using="gin"),
        CheckConstraint("direction IN ('INCOMING', 'OUTGOING')", name="direction"),
        CheckConstraint(
            "processing_status IN ('PENDING', 'ANALYSED', 'FAILED', 'NOT_NEEDED')",
            name="processing_status",
        ),
        CheckConstraint(
            "owner_priority IN ('URGENT', 'IMPORTANT', 'NORMAL', 'SPAM')",
            name="owner_priority",
        ),
    )

    connected_account_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("connected_accounts.id"))
    sender_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("email_addresses.id"), index=True)
    direction: Mapped[str] = mapped_column(Text)
    # The names that the mailbox itself uses, whichever provider it is
    gmail_message_id: Mapped[str] = mapped_column(Text)
    gmail_thread_id: Mapped[str] = mapped_column(Text)
    subject: Mapped[str] = mapped_column(Text)
    snippet: Mapped[str] = mapped_column(Text)
    body_text: Mapped[str | None] = mapped_column(Text)
    recipients: Mapped[list[str]] = mapped_column(JSONB)
    labels: Mapped[list[str]] = mapped_column(JSONB)
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    processing_status: Mapped[str] = mapped_column(Text)
    # The owner's own choice, which wins over the model's. Here and not in the summary, so that
    # reading the mail again cannot change it, and mail without a summary can have one.
    owner_priority: Mapped[str | None] = mapped_column(Text)


class EmailSummary(RecordMixin, Base):
    __tablename__ = "email_summaries"
    __table_args__ = (
        CheckConstraint(
            "priority IN ('URGENT', 'IMPORTANT', 'NORMAL', 'SPAM')",
            name="priority",
        ),
    )

    email_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("emails.id"), unique=True)
    priority: Mapped[str] = mapped_column(Text, index=True)
    summary: Mapped[str] = mapped_column(Text)
    requires_reply: Mapped[bool] = mapped_column(Boolean)
    action_items: Mapped[list[str]] = mapped_column(JSONB)
    deadline: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # The words in the email that the deadline came from
    deadline_text: Mapped[str | None] = mapped_column(Text)
    model: Mapped[str] = mapped_column(Text)
    prompt_version: Mapped[str] = mapped_column(Text)
