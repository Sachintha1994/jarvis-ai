import uuid
from dataclasses import dataclass

from sqlalchemy import and_, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Direction, Email, EmailAddress


@dataclass(frozen=True)
class SenderRule:
    sender: EmailAddress
    email_count: int


class SenderRuleRepository:
    """Rules are kept on the address itself."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def list(
        self, user_id: uuid.UUID, sender_id: uuid.UUID | None = None
    ) -> list[SenderRule]:
        """The newest first."""
        query = (
            select(EmailAddress, func.count(Email.id))
            .outerjoin(
                Email,
                and_(Email.sender_id == EmailAddress.id, Email.direction == Direction.INCOMING),
            )
            .where(EmailAddress.user_id == user_id, EmailAddress.rule_priority.is_not(None))
            .group_by(EmailAddress.id)
            .order_by(EmailAddress.rule_set_at.desc(), EmailAddress.id)
        )
        if sender_id is not None:
            query = query.where(EmailAddress.id == sender_id)
        return [SenderRule(*row) for row in await self._session.execute(query)]

    async def sender(self, user_id: uuid.UUID, address: str) -> EmailAddress | None:
        found: EmailAddress | None = await self._session.scalar(
            select(EmailAddress).where(
                EmailAddress.user_id == user_id, EmailAddress.address == address.lower()
            )
        )
        return found

    async def sender_by_id(self, user_id: uuid.UUID, sender_id: uuid.UUID) -> EmailAddress | None:
        found: EmailAddress | None = await self._session.scalar(
            select(EmailAddress).where(
                EmailAddress.user_id == user_id, EmailAddress.id == sender_id
            )
        )
        return found
