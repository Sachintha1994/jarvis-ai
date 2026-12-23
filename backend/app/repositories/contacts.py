import uuid
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import and_, case, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Contact, Direction, Email, EmailAddress, Importance


@dataclass(frozen=True)
class ContactRow:
    contact: Contact
    addresses: list[str]
    email_count: int
    last_email_at: datetime | None


class ContactRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get(self, contact_id: uuid.UUID, user_id: uuid.UUID) -> Contact | None:
        found: Contact | None = await self._session.scalar(
            select(Contact).where(Contact.id == contact_id, Contact.user_id == user_id)
        )
        return found

    async def list(
        self,
        user_id: uuid.UUID,
        limit: int,
        q: str | None = None,
        contact_id: uuid.UUID | None = None,
    ) -> list[ContactRow]:
        """Important people first, then whoever wrote last."""
        last = func.max(Email.received_at)
        rank = case(
            (Contact.importance == Importance.HIGH, 0),
            (Contact.importance == Importance.NORMAL, 1),
            else_=2,
        )
        query = (
            select(
                Contact,
                func.array_agg(EmailAddress.address.distinct()),
                func.count(Email.id),
                last,
            )
            .join(EmailAddress, EmailAddress.contact_id == Contact.id)
            .outerjoin(
                Email,
                and_(Email.sender_id == EmailAddress.id, Email.direction == Direction.INCOMING),
            )
            .where(Contact.user_id == user_id)
            .group_by(Contact.id)
            .having(func.count(Email.id) > 0)
            .order_by(rank, last.desc(), Contact.id)
            .limit(limit)
        )
        if contact_id is not None:
            query = query.where(Contact.id == contact_id)
        if q is not None:
            query = query.where(
                or_(
                    Contact.display_name.icontains(q, autoescape=True),
                    EmailAddress.address.icontains(q, autoescape=True),
                )
            )
        return [
            ContactRow(contact, sorted(addresses), count, last_at)
            for contact, addresses, count, last_at in await self._session.execute(query)
        ]
