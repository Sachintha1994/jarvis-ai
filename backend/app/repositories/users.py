import uuid
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import User, UserSession


@dataclass(frozen=True)
class SignIn:
    """A sign-in at Google or Microsoft that was started here."""

    verifier_enc: bytes
    key_version: int
    account_id: uuid.UUID | None
    sending: bool


class UserRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get(self, user_id: uuid.UUID) -> User | None:
        return await self._session.get(User, user_id)

    async def by_email(self, email: str) -> User | None:
        found: User | None = await self._session.scalar(
            select(User).where(func.lower(User.email) == email.lower(), User.is_active)
        )
        return found

    async def first(self) -> User | None:
        """The owner. There is at most one account."""
        found: User | None = await self._session.scalar(
            select(User).order_by(User.created_at).limit(1)
        )
        return found


class SessionRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def valid(self, token_hash: bytes) -> UserSession | None:
        found: UserSession | None = await self._session.scalar(
            select(UserSession)
            .join(User, User.id == UserSession.user_id)
            .where(
                UserSession.token_hash == token_hash,
                UserSession.expires_at > func.now(),
                UserSession.revoked_at.is_(None),
                User.is_active,
            )
        )
        return found

    async def take_oauth(self, session_id: uuid.UUID, state_hash: bytes) -> SignIn | None:
        """Return what was stored at the start, once, and clear it."""
        row: UserSession | None = await self._session.scalar(
            select(UserSession)
            .where(
                UserSession.id == session_id,
                UserSession.oauth_state_hash == state_hash,
                UserSession.oauth_expires_at > func.now(),
            )
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        if row is None:
            return None
        verifier, version = row.oauth_verifier_enc, row.oauth_key_version
        account_id, row.oauth_account_id = row.oauth_account_id, None
        sending, row.oauth_sending = row.oauth_sending, False
        row.oauth_state_hash = row.oauth_verifier_enc = None
        row.oauth_key_version = row.oauth_expires_at = None
        if verifier is None or version is None:
            return None
        return SignIn(verifier, version, account_id, sending)

    async def revoke_all(self, user_id: uuid.UUID, now: datetime) -> None:
        await self._session.execute(
            update(UserSession)
            .where(UserSession.user_id == user_id, UserSession.revoked_at.is_(None))
            .values(revoked_at=now)
        )
