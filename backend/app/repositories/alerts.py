import uuid
from collections.abc import Sequence
from typing import Any

from sqlalchemy import func, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Alert


class AlertRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def add_once(self, **values: Any) -> bool:
        added = await self._session.scalar(
            insert(Alert)
            .values(**values)
            .on_conflict_do_nothing(index_elements=["user_id", "dedupe_key"])
            .returning(Alert.id)
        )
        return added is not None

    async def take(self, user_id: uuid.UUID) -> Sequence[Alert]:
        """Mark all that wait as shown. Of two windows that ask at once, one gets them."""
        taken = await self._session.scalars(
            update(Alert)
            .where(Alert.user_id == user_id, Alert.shown_at.is_(None))
            .values(shown_at=func.now())
            .returning(Alert)
        )
        return sorted(taken, key=lambda alert: alert.created_at)
