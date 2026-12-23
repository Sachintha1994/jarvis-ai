import uuid
from collections.abc import Sequence
from datetime import datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Approval, ApprovalStatus


class ApprovalRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def add_once(self, approval_id: uuid.UUID, **values: Any) -> bool:
        """Insert unless this ID exists already. Returns whether a row was added."""
        added = await self._session.scalar(
            insert(Approval)
            .values(id=approval_id, **values)
            .on_conflict_do_nothing(index_elements=["id"])
            .returning(Approval.id)
        )
        return added is not None

    async def get_for_update(self, approval_id: uuid.UUID, user_id: uuid.UUID) -> Approval | None:
        found: Approval | None = await self._session.scalar(
            select(Approval)
            .where(Approval.id == approval_id, Approval.user_id == user_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        return found

    async def list_recent(
        self, user_id: uuid.UUID, status: ApprovalStatus | None, limit: int
    ) -> Sequence[Approval]:
        query = select(Approval).where(Approval.user_id == user_id)
        if status is not None:
            query = query.where(Approval.status == status)
        rows = await self._session.scalars(
            query.order_by(Approval.created_at.desc(), Approval.id).limit(limit)
        )
        return rows.all()

    async def lock_expired(self, limit: int) -> Sequence[Approval]:
        rows = await self._session.scalars(
            select(Approval)
            .where(Approval.status == ApprovalStatus.PENDING, Approval.expires_at <= func.now())
            .order_by(Approval.expires_at)
            .limit(limit)
            .with_for_update(skip_locked=True)
        )
        return rows.all()

    async def database_time(self) -> datetime:
        now: datetime = (await self._session.scalars(select(func.now()))).one()
        return now
