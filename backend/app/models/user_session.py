import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, LargeBinary, false
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, RecordMixin


class UserSession(RecordMixin, Base):
    __tablename__ = "user_sessions"

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), index=True)
    token_hash: Mapped[bytes] = mapped_column(LargeBinary, unique=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # One sign-in at Google or Microsoft at a time per session. Cleared on first use.
    # Empty for the mailbox in GMAIL_ADDRESS
    oauth_account_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("connected_accounts.id"))
    # The permission to email the briefing, instead of a mailbox to read
    oauth_sending: Mapped[bool] = mapped_column(Boolean, server_default=false())
    oauth_state_hash: Mapped[bytes | None] = mapped_column(LargeBinary)
    oauth_verifier_enc: Mapped[bytes | None] = mapped_column(LargeBinary)
    oauth_key_version: Mapped[int | None] = mapped_column(Integer)
    oauth_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
