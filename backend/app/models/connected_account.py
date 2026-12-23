import uuid
from datetime import datetime
from enum import StrEnum

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Integer,
    LargeBinary,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, RecordMixin


class Provider(StrEnum):
    GMAIL = "GMAIL"
    # Outlook.com and Microsoft 365
    OUTLOOK = "OUTLOOK"
    # Any other mail server, with a password
    IMAP = "IMAP"


class AccountStatus(StrEnum):
    ACTIVE = "ACTIVE"
    NEEDS_REAUTH = "NEEDS_REAUTH"
    DISCONNECTED = "DISCONNECTED"


class ConnectedAccount(RecordMixin, Base):
    __tablename__ = "connected_accounts"
    __table_args__ = (
        UniqueConstraint("user_id", "provider", "external_account_id"),
        CheckConstraint("provider IN ('GMAIL', 'OUTLOOK', 'IMAP')", name="provider"),
        CheckConstraint(
            "provider <> 'IMAP' OR (imap_host IS NOT NULL AND imap_port IS NOT NULL "
            "AND imap_username IS NOT NULL)",
            name="imap_server",
        ),
        CheckConstraint("status IN ('ACTIVE', 'NEEDS_REAUTH', 'DISCONNECTED')", name="status"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    provider: Mapped[str] = mapped_column(Text)
    external_account_id: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text)
    sync_cursor: Mapped[str | None] = mapped_column(Text)
    last_synced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    next_sync_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # The app at Google or Microsoft. Empty for the mailbox in GMAIL_ADDRESS, which uses the
    # client in the settings.
    client_id: Mapped[str | None] = mapped_column(Text)
    imap_host: Mapped[str | None] = mapped_column(Text)
    imap_port: Mapped[int | None] = mapped_column(Integer)
    imap_username: Mapped[str | None] = mapped_column(Text)
    # Google's client secret, or the IMAP password. Deleted when the owner disconnects.
    secret_enc: Mapped[bytes | None] = mapped_column(LargeBinary)
    secret_key_version: Mapped[int | None] = mapped_column(Integer)


class TokenPurpose(StrEnum):
    READ = "READ"
    # A permission of its own, for the daily briefing to the owner. It cannot read.
    SEND = "SEND"


class OAuthToken(RecordMixin, Base):
    __tablename__ = "oauth_tokens"
    __table_args__ = (
        UniqueConstraint("connected_account_id", "purpose"),
        CheckConstraint("purpose IN ('READ', 'SEND')", name="purpose"),
    )

    connected_account_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("connected_accounts.id"))
    purpose: Mapped[str] = mapped_column(Text, server_default=TokenPurpose.READ)
    access_token_enc: Mapped[bytes] = mapped_column(LargeBinary)
    refresh_token_enc: Mapped[bytes] = mapped_column(LargeBinary)
    key_version: Mapped[int] = mapped_column(Integer)
    scopes: Mapped[str] = mapped_column(Text)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
