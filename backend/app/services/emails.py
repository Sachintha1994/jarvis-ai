import base64
import binascii
import uuid
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError, NotFoundError
from app.models import Direction, Priority, User
from app.repositories.emails import EmailFilter, EmailRepository, EmailRow


def encode_cursor(row: EmailRow) -> str:
    value = f"{row.email.received_at.isoformat()}|{row.email.id}"
    return base64.urlsafe_b64encode(value.encode()).decode()


def decode_cursor(cursor: str) -> tuple[datetime, uuid.UUID]:
    try:
        moment, _, email_id = base64.urlsafe_b64decode(cursor).decode().partition("|")
        received_at = datetime.fromisoformat(moment)
        if received_at.tzinfo is None:
            raise ValueError
        return received_at, uuid.UUID(email_id)
    except (ValueError, binascii.Error):
        raise AppError("The cursor is not valid") from None


class EmailService:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session
        self._emails = EmailRepository(session)

    async def page(
        self, user_id: uuid.UUID, chosen: EmailFilter, cursor: str | None, limit: int
    ) -> tuple[list[EmailRow], str | None]:
        after = decode_cursor(cursor) if cursor else None
        rows = await self._emails.page(user_id, chosen, after, limit + 1)
        more = len(rows) > limit
        rows = rows[:limit]
        return rows, encode_cursor(rows[-1]) if more else None

    async def get(self, email_id: uuid.UUID, user_id: uuid.UUID) -> EmailRow:
        row = await self._emails.get(email_id, user_id)
        if row is None:
            raise NotFoundError("Email not found")
        return row

    async def set_priority(
        self, email_id: uuid.UUID, user_id: uuid.UUID, priority: Priority | None
    ) -> EmailRow:
        """Only in Jarvis, because it can only read the mailbox."""
        row = await self.get(email_id, user_id)
        if row.email.direction != Direction.INCOMING:
            raise NotFoundError("Email not found")
        row.email.owner_priority = priority
        await self._session.commit()
        return await self.get(email_id, user_id)

    async def day(self, user_id: uuid.UUID, day: date) -> tuple[datetime, datetime]:
        """The start and end of a day in the owner's timezone."""
        owner = await self._session.get_one(User, user_id)
        zone = ZoneInfo(owner.timezone)
        try:
            following = day + timedelta(days=1)
        except OverflowError:
            raise AppError("The date is not valid") from None
        return datetime.combine(day, time(), zone), datetime.combine(following, time(), zone)
