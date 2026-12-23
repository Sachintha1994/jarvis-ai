import uuid
from collections.abc import Sequence
from datetime import UTC, date, datetime

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import DeliveryStatus, NotificationLog

BRIEFING, EMAIL = "BRIEFING", "EMAIL"


class NotificationRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get(self, user_id: uuid.UUID, day: date) -> NotificationLog | None:
        found: NotificationLog | None = await self._session.scalar(
            select(NotificationLog).where(
                NotificationLog.user_id == user_id, NotificationLog.day == day
            )
        )
        return found

    async def latest(self, user_id: uuid.UUID, limit: int) -> Sequence[NotificationLog]:
        found = await self._session.scalars(
            select(NotificationLog)
            .where(NotificationLog.user_id == user_id)
            .order_by(NotificationLog.day.desc())
            .limit(limit)
        )
        return found.all()

    async def record(
        self,
        user_id: uuid.UUID,
        day: date,
        recipient: str,
        status: DeliveryStatus,
        error: str | None = None,
    ) -> None:
        """An attempt is counted when it ends."""
        values = {
            "recipient": recipient,
            "status": status,
            "error": error,
            "sent_at": datetime.now(UTC) if status is DeliveryStatus.SENT else None,
        }
        ended = int(status is not DeliveryStatus.SENDING)
        await self._session.execute(
            insert(NotificationLog)
            .values(
                user_id=user_id, kind=BRIEFING, channel=EMAIL, day=day, attempts=ended, **values
            )
            .on_conflict_do_update(
                index_elements=["user_id", "kind", "channel", "day"],
                set_={
                    **values,
                    "attempts": NotificationLog.attempts + ended,
                    "updated_at": func.now(),
                },
            )
        )
