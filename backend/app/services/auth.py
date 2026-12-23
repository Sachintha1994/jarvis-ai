import asyncio
import hashlib
import secrets
import time
import uuid
from collections import defaultdict, deque
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import ConflictError, TooManyRequestsError, UnauthorizedError
from app.models import User, UserSession
from app.repositories.users import SessionRepository, UserRepository
from app.services.audit import Actor, record_audit

SESSION_LIFETIME = timedelta(days=14)
MIN_PASSWORD_LENGTH = 12
PLACEHOLDER_HASH = "!"

_hasher = PasswordHasher()
# Checked when the email is unknown, so the answer takes the same time either way
_DUMMY_HASH = _hasher.hash(secrets.token_hex(16))


def hash_token(token: str) -> bytes:
    """Tokens are long and random, so a plain hash is enough."""
    return hashlib.sha256(token.encode()).digest()


def _password_matches(password_hash: str, password: str) -> bool:
    try:
        return _hasher.verify(password_hash, password)
    except (VerificationError, InvalidHashError):
        return False


class RateLimiter:
    """Counts recent requests in memory. Enough for one API process."""

    def __init__(self, limit: int, seconds: float = 60) -> None:
        self._limit = limit
        self._seconds = seconds
        self._recent: defaultdict[str, deque[float]] = defaultdict(deque)

    def check(self, key: str) -> None:
        now = time.monotonic()
        if len(self._recent) > 10_000:
            self._recent.clear()
        recent = self._recent[key]
        while recent and recent[0] <= now - self._seconds:
            recent.popleft()
        if len(recent) >= self._limit:
            wait = int(recent[0] + self._seconds - now) + 1
            raise TooManyRequestsError("Too many requests. Try again shortly.", wait)
        recent.append(now)


@dataclass(frozen=True)
class CurrentSession:
    id: uuid.UUID
    user_id: uuid.UUID


class AuthService:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session
        self._users = UserRepository(session)
        self._sessions = SessionRepository(session)

    async def log_in(self, email: str, password: str, ip_address: str | None) -> str:
        """Return a new session token. Unknown email and wrong password look the same."""
        user = await self._users.by_email(email)
        stored = user.password_hash if user else _DUMMY_HASH
        matches = await asyncio.to_thread(_password_matches, stored, password)
        if user is not None:
            record_audit(
                self._session,
                user_id=user.id,
                actor=Actor.OWNER,
                action="login.succeeded" if matches else "login.failed",
                entity_type="user",
                entity_id=user.id,
                ip_address=ip_address,
            )
        if user is None or not matches:
            await self._session.commit()
            raise UnauthorizedError("Wrong email or password")
        token = secrets.token_urlsafe(32)
        self._session.add(
            UserSession(
                user_id=user.id,
                token_hash=hash_token(token),
                expires_at=datetime.now(UTC) + SESSION_LIFETIME,
            )
        )
        await self._session.commit()
        return token

    async def authenticate(self, token: str | None) -> CurrentSession:
        found = await self._sessions.valid(hash_token(token)) if token else None
        if found is None:
            raise UnauthorizedError("Log in first")
        return CurrentSession(id=found.id, user_id=found.user_id)

    async def log_out(self, current: CurrentSession) -> None:
        stored = await self._session.get_one(UserSession, current.id)
        stored.revoked_at = datetime.now(UTC)
        await self._session.commit()

    async def get_user(self, user_id: uuid.UUID) -> User:
        user = await self._users.get(user_id)
        if user is None:
            raise UnauthorizedError("Log in first")
        return user

    async def create_owner(self, email: str, password: str) -> None:
        owner = await self._users.first()
        if owner is not None:
            if owner.password_hash != PLACEHOLDER_HASH:
                raise ConflictError("The owner account already exists")
            # The Phase 2 self-check made this row. Its history is kept.
            owner.email = email
            owner.display_name = email.partition("@")[0]
            owner.password_hash = await asyncio.to_thread(_hasher.hash, password)
        else:
            self._session.add(
                User(
                    email=email,
                    display_name=email.partition("@")[0],
                    password_hash=await asyncio.to_thread(_hasher.hash, password),
                )
            )
        await self._session.commit()

    async def change_password(self, password: str) -> None:
        """Also ends every session."""
        owner = await self._users.first()
        if owner is None:
            raise ConflictError("There is no account yet")
        owner.password_hash = await asyncio.to_thread(_hasher.hash, password)
        await self._sessions.revoke_all(owner.id, datetime.now(UTC))
        record_audit(
            self._session,
            user_id=owner.id,
            actor=Actor.OWNER,
            action="password.changed",
            entity_type="user",
            entity_id=owner.id,
        )
        await self._session.commit()
