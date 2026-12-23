"""Reply drafts for the owner to check, change and copy. Nothing here can send one."""

import re
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import ConflictError, NotFoundError, PermanentJobError
from app.database.session import Database
from app.models import SAMPLE_MODEL, Direction, DraftStatus, Priority, User
from app.repositories.drafts import DRAFT_JOB, DraftRepository, DraftRow
from app.repositories.emails import EmailRepository, EmailRow
from app.services.jobs import enqueue

# The owner is waiting for it, as for an answer in the chat
ASKED_PRIORITY = 10
# After all mail has been read, offers included
PLANNED_PRIORITY = -2
# Older mail is not worth the model's time unless the owner asks
PLAN_FOR = timedelta(days=2)

_LINK = re.compile(r"(?:https?://|www\.)\S+", re.IGNORECASE)
# The small model sometimes leaves a gap with nothing in it, which is easy to miss
_EMPTY_GAP = re.compile(r"\[\s*\]")


class DraftMissingError(PermanentJobError):
    code = "draft_missing"


@dataclass(frozen=True)
class EmailToAnswer:
    sender_name: str
    subject: str
    body: str
    received_at: datetime  # in the owner's timezone
    now: datetime
    # The owner's own words, which are an instruction. The rest is from the sender.
    wish: str | None


async def plan_draft(session: AsyncSession, user_id: uuid.UUID, row: EmailRow) -> None:
    """In the transaction that saves the summary. Safe to repeat."""
    owner = await session.get_one(User, user_id)
    recent = row.email.received_at > datetime.now(UTC) - PLAN_FOR
    if not owner.draft_replies or row.replied or not recent:
        return
    request_id = uuid.uuid4()
    if await DraftRepository(session).start_once(row.email.id, request_id):
        await _queue(session, user_id, request_id, PLANNED_PRIORITY)


async def _queue(
    session: AsyncSession, user_id: uuid.UUID, request_id: uuid.UUID, priority: int
) -> None:
    await enqueue(
        session,
        user_id=user_id,
        kind=DRAFT_JOB,
        payload={"request_id": str(request_id)},
        dedupe_key=str(request_id),
        priority=priority,
    )


class DraftService:
    """The owner's side."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session
        self._drafts = DraftRepository(session)
        self._emails = EmailRepository(session)

    async def get(self, email_id: uuid.UUID, user_id: uuid.UUID) -> DraftRow | None:
        return await self._drafts.get(email_id, user_id)

    async def request(self, email_id: uuid.UUID, user_id: uuid.UUID, wish: str | None) -> EmailRow:
        """Write one now. It takes the place of an earlier draft, or of one being written."""
        row = await self._emails.get(email_id, user_id)
        if row is None or row.email.direction != Direction.INCOMING:
            raise NotFoundError("Email not found")
        if row.priority == Priority.SPAM:
            raise ConflictError("This email is marked as spam. It is safer not to answer it.")
        request_id = uuid.uuid4()
        await self._drafts.start(email_id, request_id, wish)
        await _queue(self._session, user_id, request_id, ASKED_PRIORITY)
        await self._session.commit()
        return row


class DraftWriter:
    """The worker's side. Every step names the request, so an outdated one changes nothing."""

    def __init__(self, database: Database) -> None:
        self._database = database

    async def still_wanted(self, request_id: uuid.UUID, user_id: uuid.UUID) -> bool:
        """Much can happen while a planned draft waits. One that the owner asked for is
        always written."""
        async with self._database.session() as session:
            drafts = DraftRepository(session)
            draft = await drafts.requested(request_id, user_id)
            if draft is None:
                return False
            found = await drafts.get(draft.email_id, user_id)
            if found is None or found.job is None or found.job.priority == ASKED_PRIORITY:
                return True
            owner = await session.get_one(User, user_id)
            row = await EmailRepository(session).get(draft.email_id, user_id)
            if row is not None and owner.draft_replies and row.requires_reply and not row.replied:
                return True
            await drafts.drop(request_id)
            await session.commit()
            return False

    async def load(self, request_id: uuid.UUID, user_id: uuid.UUID) -> EmailToAnswer:
        async with self._database.session() as session:
            draft = await DraftRepository(session).requested(request_id, user_id)
            if draft is None:
                raise DraftMissingError
            row = await EmailRepository(session).get(draft.email_id, user_id)
            if row is None:
                raise DraftMissingError
            zone = ZoneInfo((await session.get_one(User, user_id)).timezone)
            return EmailToAnswer(
                sender_name=row.sender.display_name,
                subject=row.email.subject,
                body=row.email.body_text or "",
                received_at=row.email.received_at.astimezone(zone),
                now=datetime.now(zone),
                wish=draft.wish,
            )

    async def save(
        self, request_id: uuid.UUID, text: str, *, model: str, prompt_version: str
    ) -> None:
        if model == SAMPLE_MODEL:
            await self.mark_failed(request_id)
            return
        async with self._database.session() as session:
            await DraftRepository(session).settle(
                request_id,
                status=DraftStatus.READY,
                # A hostile email could ask for a link to be passed on in the owner's name
                text=_EMPTY_GAP.sub("[...]", _LINK.sub("[link]", text)),
                model=model,
                prompt_version=prompt_version,
            )
            await session.commit()

    async def mark_failed(self, request_id: uuid.UUID) -> None:
        async with self._database.session() as session:
            await DraftRepository(session).settle(request_id, status=DraftStatus.FAILED)
            await session.commit()
