import uuid
from collections.abc import Sequence
from datetime import date
from typing import Any

from sqlalchemy import CursorResult, delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Briefing


class BriefingRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get(self, user_id: uuid.UUID, day: date) -> Briefing | None:
        found: Briefing | None = await self._session.scalar(
            select(Briefing).where(Briefing.user_id == user_id, Briefing.briefing_date == day)
        )
        return found

    async def latest(self, user_id: uuid.UUID) -> Briefing | None:
        found: Briefing | None = await self._session.scalar(
            select(Briefing)
            .where(Briefing.user_id == user_id)
            .order_by(Briefing.briefing_date.desc())
            .limit(1)
        )
        return found

    async def list(self, user_id: uuid.UUID, limit: int) -> Sequence[Briefing]:
        found = await self._session.scalars(
            select(Briefing)
            .where(Briefing.user_id == user_id)
            .order_by(Briefing.briefing_date.desc())
            .limit(limit)
        )
        return found.all()

    async def delete_before(self, user_id: uuid.UUID, day: date) -> int:
        result = await self._session.execute(
            delete(Briefing).where(Briefing.user_id == user_id, Briefing.briefing_date < day)
        )
        assert isinstance(result, CursorResult)  # noqa: S101
        return result.rowcount

    async def save(self, user_id: uuid.UUID, day: date, content: dict[str, Any]) -> None:
        """One briefing for each day. A new one replaces it."""
        values = {"content": content, "wording": None, "model": None}
        await self._session.execute(
            insert(Briefing)
            .values(user_id=user_id, briefing_date=day, **values)
            .on_conflict_do_update(
                index_elements=["user_id", "briefing_date"],
                set_={**values, "updated_at": func.now()},
            )
        )
