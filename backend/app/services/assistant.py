"""The chat with Jarvis, and what Jarvis remembers.

The owner's question is an instruction. Everything else the model sees, such as mail, is
material that may be hostile. The model can only answer, search the owner's own mail, and
propose one change, which waits for the owner's approval.
"""

import re
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.assistant.schemas import AssistantAnswer
from app.core.errors import ConflictError, NotFoundError, PermanentJobError
from app.database.session import Database
from app.models import ChatMessage, ChatRole, ChatSession, JobStatus, Memory, Task, User
from app.repositories.assistant import CHAT_JOB, AssistantRepository, ChatRow
from app.repositories.emails import EmailFilter, EmailRepository, EmailRow
from app.repositories.tasks import TaskRepository
from app.services.actions import Action
from app.services.audit import Actor, record_audit
from app.services.jobs import enqueue
from app.services.tasks import COMPLETE_TASK, CREATE_TASK

# Enough to outlast a model that is still starting
CHAT_ATTEMPTS = 5
CHAT_PRIORITY = 10
HISTORY = 8
MAX_SEARCHES = 2
MAX_MEMORIES = 40
FOUND, RECENT, TASKS = 6, 10, 20


class NewMemory(BaseModel):
    content: str = Field(min_length=1, max_length=1000)


async def _remember(session: AsyncSession, user_id: uuid.UUID, payload: NewMemory) -> None:
    session.add(Memory(user_id=user_id, content=payload.content))


REMEMBER = Action("REMEMBER", NewMemory, _remember)


class QuestionMissingError(PermanentJobError):
    code = "question_missing"


class AssistantService:
    """The owner's side."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session
        self._store = AssistantRepository(session)

    async def ask(self, user_id: uuid.UUID, text: str, chat_id: uuid.UUID | None) -> uuid.UUID:
        """Store the question and let the worker answer it. Returns the conversation."""
        if chat_id is None:
            chat = ChatSession(user_id=user_id, title=" ".join(text.split())[:80])
            self._session.add(chat)
            await self._session.flush()
        else:
            found = await self._store.lock_chat(chat_id, user_id)
            if found is None:
                raise NotFoundError("Conversation not found")
            chat = found
            last = await self._store.messages(chat.id, user_id, 1)
            if last and waiting(last[0]):
                raise ConflictError("Jarvis is still answering your last question")
            chat.updated_at = datetime.now(UTC)
        question = ChatMessage(chat_session_id=chat.id, role=ChatRole.USER, content=text)
        self._session.add(question)
        await self._session.flush()
        await enqueue(
            self._session,
            user_id=user_id,
            kind=CHAT_JOB,
            payload={"message_id": str(question.id)},
            dedupe_key=str(question.id),
            max_attempts=CHAT_ATTEMPTS,
            priority=CHAT_PRIORITY,
        )
        chat_id = chat.id
        await self._session.commit()
        return chat_id

    async def chats(self, user_id: uuid.UUID) -> Sequence[ChatSession]:
        return await self._store.chats(user_id, 30)

    async def messages(self, chat_id: uuid.UUID, user_id: uuid.UUID) -> list[ChatRow]:
        rows = await self._store.messages(chat_id, user_id, 100)
        if not rows:
            raise NotFoundError("Conversation not found")
        return rows

    async def memories(self, user_id: uuid.UUID) -> Sequence[Memory]:
        return await self._store.memories(user_id, 200)

    async def remember(self, user_id: uuid.UUID, content: str) -> Memory:
        memory = Memory(user_id=user_id, content=content)
        self._session.add(memory)
        await self._session.commit()
        await self._session.refresh(memory)
        return memory

    async def correct(self, memory_id: uuid.UUID, user_id: uuid.UUID, content: str) -> Memory:
        memory = await self._memory(memory_id, user_id)
        memory.content = content
        self._audit_memory(memory, "memory.changed")
        await self._session.commit()
        await self._session.refresh(memory)
        return memory

    async def forget(self, memory_id: uuid.UUID, user_id: uuid.UUID) -> None:
        memory = await self._memory(memory_id, user_id)
        self._audit_memory(memory, "memory.deleted")
        await self._session.delete(memory)
        await self._session.commit()

    async def _memory(self, memory_id: uuid.UUID, user_id: uuid.UUID) -> Memory:
        memory = await self._store.memory(memory_id, user_id)
        if memory is None:
            raise NotFoundError("Memory not found")
        return memory

    def _audit_memory(self, memory: Memory, action: str) -> None:
        record_audit(
            self._session,
            user_id=memory.user_id,
            actor=Actor.OWNER,
            action=action,
            entity_type="memory",
            entity_id=memory.id,
        )


def waiting(row: ChatRow) -> bool:
    """A question whose answer is still being worked on."""
    return (
        row.message.role == ChatRole.USER
        and row.job is not None
        and row.job.status in (JobStatus.QUEUED, JobStatus.RUNNING)
    )


def label(kind: str, record_id: uuid.UUID) -> str:
    return f"{kind}-{record_id.hex[:8]}"


@dataclass(frozen=True)
class Material:
    """All that the model sees for one question."""

    now: datetime  # in the owner's timezone
    question: str
    earlier: list[tuple[str, str]]  # role and text, oldest first
    memories: list[str]
    tasks: Sequence[Task]
    found: list[EmailRow]
    recent: list[EmailRow]
    mail_today: int


@dataclass(frozen=True)
class Proposal:
    type: str
    payload: dict[str, Any]


class AssistantStore:
    """The workflow's side."""

    def __init__(self, database: Database) -> None:
        self._database = database

    async def load(
        self, message_id: uuid.UUID, user_id: uuid.UUID, searches: list[str]
    ) -> Material:
        async with self._database.session() as session:
            store, emails = AssistantRepository(session), EmailRepository(session)
            question = await self._question(store, message_id, user_id)
            owner = await session.get_one(User, user_id)
            now = datetime.now(ZoneInfo(owner.timezone))
            midnight = datetime.combine(now.date(), time(), now.tzinfo)
            rows = await store.messages(question.chat_session_id, user_id, HISTORY + 1)
            # Small models seldom think of searching, so the question is searched for as well
            words = list(
                dict.fromkeys(
                    w for text in [*searches, question.content] for w in search_words(text)
                )
            )
            return Material(
                now=now,
                question=question.content,
                earlier=[
                    (row.message.role, row.message.content)
                    for row in rows
                    if row.message.id != message_id
                ],
                memories=[item.content for item in await store.memories(user_id, MAX_MEMORIES)],
                tasks=await TaskRepository(session).open(user_id, TASKS),
                found=await emails.search(user_id, words, FOUND),
                recent=await emails.page(user_id, EmailFilter(), None, RECENT),
                mail_today=(await emails.counts(user_id, midnight, midnight)).total,
            )

    async def proposal(self, user_id: uuid.UUID, answer: AssistantAnswer) -> Proposal | None:
        """Turn the model's wish into an exact change, or nothing when it does not fit."""
        async with self._database.session() as session:
            if answer.action == "COMPLETE_TASK":
                for task in await TaskRepository(session).open(user_id, TASKS):
                    if label("task", task.id) == answer.action_task:
                        payload = {"task_id": str(task.id), "title": task.title}
                        return Proposal(COMPLETE_TASK.name, payload)
                return None
            text = (answer.action_text or "").strip()
            if not text:
                return None
            if answer.action == "SAVE_NOTE":
                return Proposal(REMEMBER.name, {"content": text})
            if answer.action == "CREATE_TASK":
                owner = await session.get_one(User, user_id)
                due = parse_due(answer.action_due, owner.timezone)
                return Proposal(
                    CREATE_TASK.name, {"title": text, "due_at": due and due.isoformat()}
                )
            return None

    async def save(
        self,
        message_id: uuid.UUID,
        user_id: uuid.UUID,
        *,
        reply: str,
        sources: list[str],
        approval_id: uuid.UUID | None,
    ) -> None:
        async with self._database.session() as session:
            store = AssistantRepository(session)
            question = await self._question(store, message_id, user_id)
            await store.add_answer(
                chat_session_id=question.chat_session_id,
                content=reply,
                reply_to=message_id,
                sources=await self._sources(session, user_id, sources),
                approval_id=approval_id,
            )
            await session.commit()

    @staticmethod
    async def _sources(
        session: AsyncSession, user_id: uuid.UUID, labels: list[str]
    ) -> list[dict[str, Any]]:
        """Only mail that exists. A made-up reference disappears."""
        rows = await EmailRepository(session).by_label(user_id, labels[:5])
        return [{"id": str(row.email.id), "subject": row.email.subject} for row in rows]

    @staticmethod
    async def _question(
        store: AssistantRepository, message_id: uuid.UUID, user_id: uuid.UUID
    ) -> ChatMessage:
        question = await store.question(message_id, user_id)
        if question is None:
            raise QuestionMissingError
        return question


def without_labels(text: str) -> str:
    """Labels are for the model only. Small models sometimes repeat them."""
    return re.sub(r"\s*[\[(]?\b(?:mail|task)-[0-9a-f]{8}\b[\])]?", "", text).strip()


# Words that say nothing about which mail is meant
COMMON_WORDS = {
    "about",
    "add",
    "all",
    "and",
    "any",
    "anyone",
    "are",
    "ask",
    "asked",
    "can",
    "could",
    "did",
    "does",
    "done",
    "email",
    "emails",
    "find",
    "for",
    "from",
    "get",
    "give",
    "got",
    "had",
    "has",
    "have",
    "him",
    "his",
    "her",
    "how",
    "know",
    "latest",
    "let",
    "list",
    "mail",
    "mails",
    "make",
    "mark",
    "me",
    "message",
    "messages",
    "need",
    "new",
    "not",
    "now",
    "one",
    "please",
    "remember",
    "remind",
    "reply",
    "said",
    "say",
    "send",
    "sent",
    "should",
    "show",
    "task",
    "tasks",
    "tell",
    "that",
    "the",
    "them",
    "then",
    "there",
    "they",
    "this",
    "today",
    "tomorrow",
    "want",
    "wanted",
    "was",
    "were",
    "what",
    "when",
    "where",
    "which",
    "who",
    "why",
    "will",
    "with",
    "would",
    "write",
    "wrote",
    "you",
    "your",
    "yesterday",
    "ada",
    "heta",
    "mata",
    "mage",
    "oya",
    "mokada",
    "kiyala",
    "thiyenne",
    "thiyanawada",
    "gana",
    "gena",
    "eka",
    "ekak",
}


def search_words(text: str) -> list[str]:
    words = [word.strip(".,;:!?\"'()") for word in text.split()]
    return [word for word in words if len(word) > 2 and word.lower() not in COMMON_WORDS][:6]


def parse_due(value: str | None, timezone: str) -> datetime | None:
    """A date without a time means the end of that day."""
    if not value:
        return None
    try:
        if len(value) == len("2026-01-31"):
            due = datetime.combine(date.fromisoformat(value), time(23, 59))
        else:
            due = datetime.fromisoformat(value)
        due = (due if due.tzinfo else due.replace(tzinfo=ZoneInfo(timezone))).astimezone(UTC)
        now = datetime.now(UTC)
        return due if now - timedelta(days=1) <= due <= now + timedelta(days=730) else None
    except (ValueError, OverflowError):
        return None
