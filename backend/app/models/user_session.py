import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, LargeBinary, Text, false
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, RecordMixin


class UserSession(RecordMixin, Base):
    __tablename__ = "user_sessions"

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), index=True)
    token_hash: Mapped[bytes] = mapped_column(LargeBinary, unique=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class SignIn(RecordMixin, Base):
    """A sign-in at Google or Microsoft that was started in Jarvis. Each start has its own, so
    a second window or a double click does not end the first."""

    __tablename__ = "sign_ins"

    session_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("user_sessions.id"), index=True)
    state_hash: Mapped[bytes] = mapped_column(LargeBinary, unique=True)
    # Empty for the mailbox in GMAIL_ADDRESS
    account_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("connected_accounts.id"), index=True
    )
    # The permission to email the briefing, instead of a mailbox to read
    sending: Mapped[bool] = mapped_column(Boolean, server_default=false())
    # Cleared on first use
    verifier_enc: Mapped[bytes | None] = mapped_column(LargeBinary)
    key_version: Mapped[int] = mapped_column(Integer)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # How it ended, to say it again when the browser loads the page again. The status is 200
    # when it worked.
    result_status: Mapped[int | None] = mapped_column(Integer)
    result_detail: Mapped[str | None] = mapped_column(Text)
