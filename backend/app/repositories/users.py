import uuid
from datetime import datetime

from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import SignIn, User, UserSession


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

    async def lock_sign_in(self, session_id: uuid.UUID, state_hash: bytes) -> SignIn | None:
        """Locked, so that of two answers at the same moment only one uses it."""
        found: SignIn | None = await self._session.scalar(
            select(SignIn)
            .where(SignIn.session_id == session_id, SignIn.state_hash == state_hash)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        return found

    async def forget_sign_ins(self, user_id: uuid.UUID, before: datetime) -> None:
        """Delete the ones that ended or expired before this time."""
        sessions = select(UserSession.id).where(UserSession.user_id == user_id)
        await self._session.execute(
            delete(SignIn).where(SignIn.session_id.in_(sessions), SignIn.expires_at < before)
        )

    async def revoke_all(self, user_id: uuid.UUID, now: datetime) -> None:
        await self._session.execute(
            update(UserSession)
            .where(UserSession.user_id == user_id, UserSession.revoked_at.is_(None))
            .values(revoked_at=now)
        )
