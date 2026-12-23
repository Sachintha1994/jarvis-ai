"""Deletes old mail from Jarvis, only when the owner chose a limit. The mailbox itself is
never touched, because Jarvis can only read it."""

from datetime import UTC, datetime, timedelta

from app.database.session import Database
from app.repositories.briefings import BriefingRepository
from app.repositories.emails import EmailRepository
from app.repositories.users import UserRepository
from app.services.audit import Actor, record_audit

# For each round of housekeeping, once a minute
BATCH = 500


class Retention:
    def __init__(self, database: Database) -> None:
        self._database = database

    async def clean(self) -> int:
        """Emails with their summaries, and briefings. Tasks stay, without the link."""
        async with self._database.session() as session:
            owner = await UserRepository(session).first()
            if owner is None or owner.keep_mail_days is None:
                return 0
            limit = datetime.now(UTC) - timedelta(days=owner.keep_mail_days)
            emails = await EmailRepository(session).delete_before(owner.id, limit, BATCH)
            briefings = await BriefingRepository(session).delete_before(owner.id, limit.date())
            if emails or briefings:
                record_audit(
                    session,
                    user_id=owner.id,
                    actor=Actor.SYSTEM,
                    action="mail.expired",
                    entity_type="user",
                    entity_id=owner.id,
                    detail={"emails": emails, "briefings": briefings, "days": owner.keep_mail_days},
                )
            await session.commit()
            return emails + briefings
