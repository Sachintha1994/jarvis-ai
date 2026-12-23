"""Everything the overview screen shows, in one answer."""

import uuid
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy.ext.asyncio import AsyncSession

from app.models import ConnectedAccount, EmailAddress, User
from app.repositories.accounts import AccountRepository
from app.repositories.emails import EmailCounts, EmailRepository, EmailRow

PERIOD_DAYS = 7
LIST_LENGTH = 5


@dataclass(frozen=True)
class Overview:
    timezone: str
    mailboxes: list[tuple[ConnectedAccount, EmailCounts]]
    counts: EmailCounts
    days: list[tuple[date, int]]
    categories: list[tuple[str, int]]
    senders: list[tuple[EmailAddress, int]]
    attention: list[EmailRow]
    deadlines: list[EmailRow]


class DashboardService:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def overview(self, user_id: uuid.UUID, mailbox: uuid.UUID | None) -> Overview:
        owner = await self._session.get_one(User, user_id)
        zone = ZoneInfo(owner.timezone)
        today = datetime.now(zone).date()
        days = [today - timedelta(days=ago) for ago in reversed(range(PERIOD_DAYS))]
        since = datetime.combine(days[0], time(), zone)
        midnight = datetime.combine(today, time(), zone)

        emails = EmailRepository(self._session)
        accounts = await AccountRepository(self._session).connected(user_id)
        per_day = await emails.by_day(user_id, mailbox, since, owner.timezone)
        per_category = await emails.by_category(user_id, mailbox, since)
        return Overview(
            timezone=owner.timezone,
            mailboxes=[
                (account, await emails.counts(user_id, since, midnight, account.id))
                for account in accounts
            ],
            counts=await emails.counts(user_id, since, midnight, mailbox),
            days=[(day, per_day.get(day, 0)) for day in days],
            categories=sorted(per_category.items(), key=lambda item: -item[1]),
            senders=await emails.top_senders(user_id, mailbox, since, LIST_LENGTH),
            attention=await emails.needing_attention(user_id, mailbox, since, LIST_LENGTH),
            deadlines=await emails.upcoming(user_id, mailbox, LIST_LENGTH),
        )
