"""Reads an email for the analysis workflow, checks the model's answer and stores it."""

import re
import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.email.schemas import EmailAnalysis
from app.core.errors import PermanentJobError
from app.database.session import Database
from app.models import (
    SAMPLE_MODEL,
    Contact,
    Importance,
    ImportanceSource,
    Priority,
    ProcessingStatus,
    User,
)
from app.repositories.emails import EmailRepository, EmailRow
from app.services.drafts import plan_draft
from app.services.tasks import add_tasks_from_mail

FREQUENT_CONTACT_COUNT = 3
FREQUENT_CONTACT_PERIOD = timedelta(days=90)
LONGEST_DEADLINE = timedelta(days=730)
# Gmail's own judgement
PROMOTION_LABEL = "CATEGORY_PROMOTIONS"
# Enough to say what an offer is about. The rest is conditions and links.
PROMOTION_CHARS = 1500

_LINK = re.compile(r"https?://([^\s/<>()\[\]\"'?#]+)[^\s<>()\[\]\"']*", re.IGNORECASE)
_NO_WORDS = re.compile(r"[\W_]+")


class EmailMissingError(PermanentJobError):
    code = "email_missing"


@dataclass(frozen=True)
class EmailToAnalyse:
    sender_name: str
    sender_address: str
    sender_importance: str
    subject: str
    body: str
    received_at: datetime  # in the owner's timezone
    promotion: bool = False


def shorten_body(text: str, *, promotion: bool = False) -> str:
    """What the model needs of a mail. Tracking links can be most of it, and a small computer
    reads only some 30 tokens a second. The site of a link stays, because it tells fraud."""
    lines: list[str] = []
    seen: set[str] = set()
    for line in _LINK.sub(r"[\1]", text).splitlines():
        line = line.strip()
        if line in seen or _NO_WORDS.fullmatch(line):
            continue
        seen.add(line)
        if line:
            lines.append(line)
    short = "\n".join(lines)
    return short[:PROMOTION_CHARS] if promotion else short


def resolve_deadline(
    value: str | None, quote: str | None, source: str, received_at: datetime
) -> datetime | None:
    """Accept a deadline only if the quoted words are in the email and the date is plausible.

    `received_at` is in the owner's timezone, which also applies to dates without one.
    """
    if not value or not quote or not quote.strip():
        return None
    if " ".join(quote.split()).casefold() not in " ".join(source.split()).casefold():
        return None
    try:
        if len(value) == len("2026-01-31"):
            deadline = datetime.combine(date.fromisoformat(value), time(23, 59))
        else:
            deadline = datetime.fromisoformat(value)
        if deadline.tzinfo is None:
            deadline = deadline.replace(tzinfo=received_at.tzinfo)
        plausible = received_at - timedelta(days=1) <= deadline <= received_at + LONGEST_DEADLINE
    except (ValueError, OverflowError):
        return None
    return deadline.astimezone(UTC) if plausible else None


def settle_priority(
    analysis: EmailAnalysis,
    deadline: datetime | None,
    received_at: datetime,
    *,
    promotion: bool = False,
) -> Priority:
    """Raise the priority when there is something to do by a checked deadline.

    Small models find the date but often still call the mail NORMAL. Leaves spam alone, and
    never lets an offer be more than NORMAL, however soon it ends.
    """
    if (promotion or analysis.kind == "OFFER") and analysis.priority != Priority.SPAM:
        return Priority.NORMAL
    something_to_do = analysis.requires_reply or bool(analysis.action_items)
    if analysis.priority == Priority.SPAM or deadline is None or not something_to_do:
        return analysis.priority
    tomorrow = received_at.date() + timedelta(days=1)
    if deadline.astimezone(received_at.tzinfo).date() <= tomorrow:
        return Priority.URGENT
    return Priority.IMPORTANT if analysis.priority == Priority.NORMAL else analysis.priority


class EmailAnalysisStore:
    def __init__(self, database: Database) -> None:
        self._database = database

    async def load(self, email_id: uuid.UUID, user_id: uuid.UUID) -> EmailToAnalyse:
        async with self._database.session() as session:
            row = await self._get(session, email_id, user_id)
            contact = await session.get_one(Contact, row.sender.contact_id)
            if contact.importance_source == ImportanceSource.INFERRED:
                written = await EmailRepository(session).written_to(
                    user_id, row.sender.address, FREQUENT_CONTACT_PERIOD
                )
                frequent = written >= FREQUENT_CONTACT_COUNT
                contact.importance = Importance.HIGH if frequent else Importance.NORMAL
            result = await self._to_analyse(session, row, contact.importance, user_id)
            await session.commit()
            return result

    async def save(
        self,
        email_id: uuid.UUID,
        user_id: uuid.UUID,
        analysis: EmailAnalysis,
        *,
        model: str,
        prompt_version: str,
    ) -> None:
        async with self._database.session() as session:
            row = await self._get(session, email_id, user_id)
            email = await self._to_analyse(session, row, Importance.NORMAL, user_id)
            # Spam and offers often demand action, and that must not reach the owner's lists
            unasked = (
                analysis.priority == Priority.SPAM or analysis.kind == "OFFER" or email.promotion
            )
            deadline = None
            if not unasked:
                source = f"{email.subject}\n{email.body}"
                deadline = resolve_deadline(
                    analysis.deadline, analysis.deadline_text, source, email.received_at
                )
            priority = settle_priority(
                analysis, deadline, email.received_at, promotion=email.promotion
            )
            # The owner may have judged the mail or its sender before the model came to it
            chosen = Priority(row.owners_priority or priority)
            if not unasked and model != SAMPLE_MODEL and chosen != Priority.SPAM:
                await add_tasks_from_mail(
                    session, user_id, email_id, analysis.action_items, chosen, deadline
                )
            await EmailRepository(session).save_summary(
                email_id,
                priority=priority,
                summary=analysis.summary,
                requires_reply=analysis.requires_reply and not unasked,
                action_items=[] if unasked else analysis.action_items,
                deadline=deadline,
                deadline_text=analysis.deadline_text if deadline else None,
                model=model,
                prompt_version=prompt_version,
            )
            row.email.processing_status = ProcessingStatus.ANALYSED
            wants_reply = analysis.requires_reply and not unasked and chosen != Priority.SPAM
            if wants_reply and model != SAMPLE_MODEL:
                await plan_draft(session, user_id, row)
            await session.commit()

    async def mark_failed(self, email_id: uuid.UUID, user_id: uuid.UUID) -> None:
        async with self._database.session() as session:
            row = await self._get(session, email_id, user_id)
            row.email.processing_status = ProcessingStatus.FAILED
            await session.commit()

    @staticmethod
    async def _get(session: AsyncSession, email_id: uuid.UUID, user_id: uuid.UUID) -> EmailRow:
        row = await EmailRepository(session).get(email_id, user_id)
        if row is None:
            raise EmailMissingError
        return row

    @staticmethod
    async def _to_analyse(
        session: AsyncSession, row: EmailRow, importance: str, user_id: uuid.UUID
    ) -> EmailToAnalyse:
        owner = await session.get_one(User, user_id)
        promotion = PROMOTION_LABEL in row.email.labels
        return EmailToAnalyse(
            sender_name=row.sender.display_name,
            sender_address=row.sender.address,
            sender_importance=importance,
            subject=row.email.subject,
            body=shorten_body(row.email.body_text or "", promotion=promotion),
            received_at=row.email.received_at.astimezone(ZoneInfo(owner.timezone)),
            promotion=promotion,
        )
