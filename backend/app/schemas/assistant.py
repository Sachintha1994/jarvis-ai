import uuid
from datetime import datetime
from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, StringConstraints

from app.models import ChatRole, JobStatus
from app.repositories.assistant import ChatRow
from app.schemas.approval import ApprovalResponse
from app.services.assistant import waiting


class Question(BaseModel):
    message: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]
    chat_id: uuid.UUID | None = None


class ChatAccepted(BaseModel):
    chat_id: uuid.UUID


class ChatSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    title: str
    updated_at: datetime


class ChatList(BaseModel):
    items: list[ChatSummary]


class Source(BaseModel):
    id: uuid.UUID
    subject: str


class MessageResponse(BaseModel):
    """An answer was written by a language model. Show it as plain text."""

    id: uuid.UUID
    role: ChatRole
    content: str
    created_at: datetime
    sources: list[Source]
    approval: ApprovalResponse | None
    # About a question: is the answer still coming? `problem` says what is in the way.
    status: Literal["DONE", "WAITING", "FAILED"]
    problem: str | None

    @classmethod
    def from_row(cls, row: ChatRow) -> Self:
        message, job = row.message, row.job
        failed = job is not None and job.status == JobStatus.DEAD
        return cls(
            id=message.id,
            role=ChatRole(message.role),
            content=message.content,
            created_at=message.created_at,
            sources=[Source.model_validate(item) for item in message.sources],
            approval=ApprovalResponse.model_validate(row.approval) if row.approval else None,
            status="WAITING" if waiting(row) else "FAILED" if failed else "DONE",
            problem=job.last_error if job else None,
        )


class MessageList(BaseModel):
    items: list[MessageResponse]


class MemoryCreate(BaseModel):
    content: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)]


class MemoryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    content: str
    created_at: datetime


class MemoryList(BaseModel):
    items: list[MemoryResponse]
