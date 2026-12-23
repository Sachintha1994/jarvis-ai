import uuid
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict

from app.models import DeliveryStatus, Priority, TaskPriority


class BriefingCounts(BaseModel):
    """Mail of the 24 hours before. `not_read` has not been read by a model."""

    total: int
    urgent: int
    important: int
    needs_reply: int
    not_read: int


class BriefingMail(BaseModel):
    id: uuid.UUID
    subject: str
    sender: str
    summary: str
    priority: Priority | None


class BriefingTask(BaseModel):
    id: uuid.UUID
    title: str
    priority: TaskPriority
    due_at: datetime | None
    due_today: bool


class TopItem(BaseModel):
    type: Literal["EMAIL", "TASK"]
    id: uuid.UUID
    title: str


class BriefingMailbox(BaseModel):
    id: uuid.UUID
    address: str
    email: BriefingCounts
    mail: list[BriefingMail]
    # What happened in this mailbox, in the model's words
    wording: str | None


class BriefingContent(BaseModel):
    email: BriefingCounts
    # Only with more than one mailbox
    mailboxes: list[BriefingMailbox] = []
    open_tasks: int
    attention: list[BriefingMail]
    tasks: list[BriefingTask]
    top: list[TopItem]


class BriefingResponse(BaseModel):
    """`wording` was written by a language model. Show it as plain text."""

    model_config = ConfigDict(from_attributes=True)

    briefing_date: date
    updated_at: datetime
    wording: str | None
    content: BriefingContent
    # A job is still at work on it, so the wording may be missing or change
    writing: bool = False


class BriefingItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    briefing_date: date
    wording: str | None


class BriefingList(BaseModel):
    items: list[BriefingItem]


class Delivery(BaseModel):
    """`error` is a code. SENDING for more than a few minutes means that Jarvis stopped."""

    model_config = ConfigDict(from_attributes=True)

    day: date
    recipient: str
    status: DeliveryStatus
    attempts: int
    error: str | None
    sent_at: datetime | None


class DeliveryList(BaseModel):
    items: list[Delivery]


class BriefingRequested(BaseModel):
    job_id: uuid.UUID
