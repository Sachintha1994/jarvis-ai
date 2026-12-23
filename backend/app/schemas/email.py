import uuid
from datetime import datetime
from typing import Annotated, Any, Self

from pydantic import BaseModel, ConfigDict, StringConstraints

from app.models import DraftStatus, JobStatus, Priority, ProcessingStatus
from app.repositories.drafts import DraftRow
from app.repositories.emails import EmailRow


class SenderResponse(BaseModel):
    name: str
    address: str


class SummaryResponse(BaseModel):
    """Written by a language model. Show it as plain text."""

    # What the model said. The priority that counts is the one of the email.
    priority: Priority
    summary: str
    requires_reply: bool
    replied: bool
    action_items: list[str]
    deadline: datetime | None
    deadline_text: str | None


class EmailResponse(BaseModel):
    id: uuid.UUID
    # The address of the owner's mailbox that it is in
    mailbox: str
    sender: SenderResponse
    subject: str
    snippet: str
    received_at: datetime
    processing_status: ProcessingStatus
    # null until the model has read it or the owner has chosen one, for it or for its sender
    priority: Priority | None
    priority_set_by_owner: bool
    # What the owner decided for all mail from this sender
    sender_rule: Priority | None
    analysis: SummaryResponse | None

    @classmethod
    def from_row(cls, row: EmailRow) -> Self:
        return cls.model_validate(cls._values(row))

    @staticmethod
    def _values(row: EmailRow) -> dict[str, Any]:
        email, summary = row.email, row.summary
        return {
            "id": email.id,
            "mailbox": row.mailbox,
            "sender": {"name": row.sender.display_name, "address": row.sender.address},
            "subject": email.subject,
            "snippet": email.snippet,
            "body_text": email.body_text,
            "received_at": email.received_at,
            "processing_status": email.processing_status,
            "priority": row.priority,
            "priority_set_by_owner": email.owner_priority is not None,
            "sender_rule": row.sender.rule_priority,
            "analysis": summary
            and {
                "priority": summary.priority,
                "summary": summary.summary,
                "requires_reply": row.requires_reply,
                "replied": row.replied,
                "action_items": summary.action_items,
                "deadline": summary.deadline,
                "deadline_text": summary.deadline_text,
            },
        }


class DraftResponse(BaseModel):
    """Written by a language model for the owner to check, change and copy. Jarvis cannot
    send it."""

    status: DraftStatus
    # Empty until it is READY
    text: str | None
    # What the owner wanted it to say
    wish: str | None
    # False while it only waits for the model to have nothing else to do
    asked: bool
    # Why it is late or has failed
    problem: str | None
    updated_at: datetime

    @classmethod
    def from_row(cls, row: DraftRow) -> Self:
        draft, job = row.draft, row.job
        status = DraftStatus(draft.status)
        if status is DraftStatus.WAITING and (job is None or job.status == JobStatus.DEAD):
            status = DraftStatus.FAILED
        return cls(
            status=status,
            text=draft.text,
            wish=draft.wish,
            asked=job is not None and job.priority > 0,
            problem=job.last_error if job else None,
            updated_at=draft.updated_at,
        )


class DraftRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # In the owner's words, such as "say yes, but only after Friday"
    wish: Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)] | None = None


class EmailDetail(EmailResponse):
    body_text: str | None
    draft: DraftResponse | None

    @classmethod
    def with_draft(cls, row: EmailRow, draft: DraftRow | None) -> Self:
        return cls.model_validate(
            cls._values(row) | {"draft": draft and DraftResponse.from_row(draft)}
        )


class EmailUpdate(BaseModel):
    """Changes only what Jarvis stores. The mailbox stays as it is."""

    model_config = ConfigDict(extra="forbid")

    # null goes back to the model's judgement
    priority: Priority | None


class EmailPage(BaseModel):
    items: list[EmailResponse]
    next_cursor: str | None


class SyncResponse(BaseModel):
    job_ids: list[uuid.UUID]
