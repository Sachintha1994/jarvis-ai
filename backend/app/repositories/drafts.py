import uuid
from dataclasses import dataclass
from typing import Any

from sqlalchemy import String, cast, delete, func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import ConnectedAccount, DraftStatus, Email, Job, ReplyDraft

DRAFT_JOB = "reply_draft"


@dataclass(frozen=True)
class DraftRow:
    draft: ReplyDraft
    # The work on it
    job: Job | None


class DraftRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get(self, email_id: uuid.UUID, user_id: uuid.UUID) -> DraftRow | None:
        query = (
            select(ReplyDraft, Job)
            .join(Email, Email.id == ReplyDraft.email_id)
            .join(ConnectedAccount, ConnectedAccount.id == Email.connected_account_id)
            .outerjoin(
                Job,
                (Job.kind == DRAFT_JOB) & (Job.dedupe_key == cast(ReplyDraft.request_id, String)),
            )
            .where(ReplyDraft.email_id == email_id, ConnectedAccount.user_id == user_id)
        )
        row = (await self._session.execute(query)).first()
        return DraftRow(*row) if row else None

    async def requested(self, request_id: uuid.UUID, user_id: uuid.UUID) -> ReplyDraft | None:
        """None when a newer request has taken its place."""
        found: ReplyDraft | None = await self._session.scalar(
            select(ReplyDraft)
            .join(Email, Email.id == ReplyDraft.email_id)
            .join(ConnectedAccount, ConnectedAccount.id == Email.connected_account_id)
            .where(ReplyDraft.request_id == request_id, ConnectedAccount.user_id == user_id)
        )
        return found

    async def start(self, email_id: uuid.UUID, request_id: uuid.UUID, wish: str | None) -> None:
        """Take the place of whatever draft there is."""
        values = {
            "request_id": request_id,
            "wish": wish,
            "status": DraftStatus.WAITING,
            "text": None,
            "model": None,
            "prompt_version": None,
        }
        await self._session.execute(
            insert(ReplyDraft)
            .values(email_id=email_id, **values)
            .on_conflict_do_update(
                index_elements=["email_id"], set_={**values, "updated_at": func.now()}
            )
        )

    async def start_once(self, email_id: uuid.UUID, request_id: uuid.UUID) -> bool:
        """Returns False when the email already has a draft."""
        added = await self._session.scalar(
            insert(ReplyDraft)
            .values(email_id=email_id, request_id=request_id)
            .on_conflict_do_nothing(index_elements=["email_id"])
            .returning(ReplyDraft.id)
        )
        return added is not None

    async def settle(self, request_id: uuid.UUID, **values: Any) -> None:
        """Does nothing when a newer request has taken its place."""
        await self._session.execute(
            update(ReplyDraft).where(ReplyDraft.request_id == request_id).values(**values)
        )

    async def drop(self, request_id: uuid.UUID) -> None:
        await self._session.execute(delete(ReplyDraft).where(ReplyDraft.request_id == request_id))
