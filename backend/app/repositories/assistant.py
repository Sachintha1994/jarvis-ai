import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from sqlalchemy import String, cast, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Approval, ChatMessage, ChatRole, ChatSession, Job, Memory

CHAT_JOB = "assistant"


@dataclass(frozen=True)
class ChatRow:
    """`job` is the work on a question. `approval` belongs to an answer that proposes
    something."""

    message: ChatMessage
    job: Job | None
    approval: Approval | None


class AssistantRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def memories(self, user_id: uuid.UUID, limit: int) -> Sequence[Memory]:
        found = await self._session.scalars(
            select(Memory)
            .where(Memory.user_id == user_id)
            .order_by(Memory.created_at.desc(), Memory.id)
            .limit(limit)
        )
        return found.all()

    async def memory(self, memory_id: uuid.UUID, user_id: uuid.UUID) -> Memory | None:
        found: Memory | None = await self._session.scalar(
            select(Memory).where(Memory.id == memory_id, Memory.user_id == user_id)
        )
        return found

    async def chats(self, user_id: uuid.UUID, limit: int) -> Sequence[ChatSession]:
        found = await self._session.scalars(
            select(ChatSession)
            .where(ChatSession.user_id == user_id)
            .order_by(ChatSession.updated_at.desc(), ChatSession.id)
            .limit(limit)
        )
        return found.all()

    async def lock_chat(self, chat_id: uuid.UUID, user_id: uuid.UUID) -> ChatSession | None:
        found: ChatSession | None = await self._session.scalar(
            select(ChatSession)
            .where(ChatSession.id == chat_id, ChatSession.user_id == user_id)
            .with_for_update()
        )
        return found

    async def messages(self, chat_id: uuid.UUID, user_id: uuid.UUID, limit: int) -> list[ChatRow]:
        """The newest messages, oldest first."""
        query = (
            select(ChatMessage, Job, Approval)
            .join(ChatSession, ChatSession.id == ChatMessage.chat_session_id)
            .outerjoin(
                Job, (Job.kind == CHAT_JOB) & (Job.dedupe_key == cast(ChatMessage.id, String))
            )
            .outerjoin(Approval, Approval.id == ChatMessage.approval_id)
            .where(ChatSession.id == chat_id, ChatSession.user_id == user_id)
            .order_by(ChatMessage.created_at.desc())
            .limit(limit)
        )
        rows = [ChatRow(*row) for row in await self._session.execute(query)]
        return rows[::-1]

    async def question(self, message_id: uuid.UUID, user_id: uuid.UUID) -> ChatMessage | None:
        found: ChatMessage | None = await self._session.scalar(
            select(ChatMessage)
            .join(ChatSession, ChatSession.id == ChatMessage.chat_session_id)
            .where(
                ChatMessage.id == message_id,
                ChatMessage.role == ChatRole.USER,
                ChatSession.user_id == user_id,
            )
        )
        return found

    async def add_answer(self, **values: Any) -> None:
        await self._session.execute(
            insert(ChatMessage)
            .values(role=ChatRole.ASSISTANT, **values)
            .on_conflict_do_nothing(index_elements=["reply_to"])
        )
