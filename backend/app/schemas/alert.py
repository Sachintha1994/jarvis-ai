import uuid
from datetime import datetime
from typing import Self

from pydantic import BaseModel

from app.models import AlertKind
from app.services.alerts import DueAlert


class AlertResponse(BaseModel):
    """About an email or a task. Show the title as plain text: a stranger may have written it."""

    id: uuid.UUID
    kind: AlertKind
    title: str
    # Who wrote the email. Empty for a task.
    sender: str | None
    due_at: datetime | None
    email_id: uuid.UUID | None

    @classmethod
    def from_due(cls, due: DueAlert) -> Self:
        email, task = due.email, due.task
        return cls(
            id=due.alert.id,
            kind=AlertKind(due.alert.kind),
            title=(task.title if task else email.email.subject if email else "")[:200],
            sender=email and (email.sender.display_name or email.sender.address),
            due_at=due.alert.due_at,
            email_id=due.alert.email_id,
        )


class AlertList(BaseModel):
    items: list[AlertResponse]
