import uuid
from datetime import time
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import ConflictError
from app.models import OAuthToken, TokenPurpose, User
from app.repositories.accounts import AccountRepository
from app.services.audit import Actor, record_audit


class PreferenceService:
    def __init__(self, session: AsyncSession, main_address: str) -> None:
        self._session = session
        self._main_address = main_address

    async def may_send(self, user_id: uuid.UUID) -> bool:
        accounts = AccountRepository(self._session)
        account = await accounts.main(user_id, self._main_address)
        return account is not None and await accounts.may_send(account.id)

    async def _send_token(self, user_id: uuid.UUID) -> OAuthToken | None:
        accounts = AccountRepository(self._session)
        account = await accounts.main(user_id, self._main_address)
        if account is None:
            return None
        return await accounts.lock_token(account.id, TokenPurpose.SEND)

    async def update(self, user_id: uuid.UUID, changes: dict[str, Any]) -> User:
        owner = await self._session.get_one(User, user_id)
        if "briefing_email" in changes:
            token = await self._send_token(user_id)
            if changes["briefing_email"] and token is None:
                raise ConflictError("Give the permission at Google first.")
            if not changes["briefing_email"] and token is not None:
                # Google is not told, because that would also end the permission to read
                await self._session.delete(token)
        for name, value in changes.items():
            # A clock time in the owner's timezone, whatever offset came with it
            setattr(owner, name, value.replace(tzinfo=None) if isinstance(value, time) else value)
        record_audit(
            self._session,
            user_id=user_id,
            actor=Actor.OWNER,
            action="preferences.changed",
            entity_type="user",
            entity_id=user_id,
            detail={"fields": sorted(changes)},
        )
        await self._session.commit()
        await self._session.refresh(owner)
        return owner
