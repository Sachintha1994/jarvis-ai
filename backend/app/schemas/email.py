import uuid
from datetime import datetime
from typing import Self

from pydantic import BaseModel

from app.models import Priority, ProcessingStatus
from app.repositories.emails import EmailRow


class SenderResponse(BaseModel):
    name: str
    address: str


class SummaryResponse(BaseModel):
    """Written by a language model. Show it as plain text."""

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
    analysis: SummaryResponse | None

    @classmethod
    def from_row(cls, row: EmailRow) -> Self:
        email, summary = row.email, row.summary
        return cls.model_validate(
            {
                "id": email.id,
                "mailbox": row.mailbox,
                "sender": {"name": row.sender.display_name, "address": row.sender.address},
                "subject": email.subject,
                "snippet": email.snippet,
                "body_text": email.body_text,
                "received_at": email.received_at,
                "processing_status": email.processing_status,
                "analysis": summary
                and {
                    "priority": summary.priority,
                    "summary": summary.summary,
                    "requires_reply": summary.requires_reply,
                    "replied": row.replied,
                    "action_items": summary.action_items,
                    "deadline": summary.deadline,
                    "deadline_text": summary.deadline_text,
                },
            }
        )


class EmailDetail(EmailResponse):
    body_text: str | None


class EmailPage(BaseModel):
    items: list[EmailResponse]
    next_cursor: str | None


class SyncResponse(BaseModel):
    job_ids: list[uuid.UUID]
