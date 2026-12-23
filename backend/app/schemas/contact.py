import uuid
from datetime import datetime
from typing import Annotated, Self

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from app.models import Importance
from app.repositories.contacts import ContactRow


class ContactResponse(BaseModel):
    id: uuid.UUID
    name: str
    addresses: list[str]
    importance: Importance
    # False when Jarvis worked the importance out itself
    importance_set_by_owner: bool
    notes: str | None
    email_count: int
    last_email_at: datetime | None

    @classmethod
    def from_row(cls, row: ContactRow) -> Self:
        contact = row.contact
        return cls(
            id=contact.id,
            name=contact.display_name,
            addresses=row.addresses,
            importance=Importance(contact.importance),
            importance_set_by_owner=contact.importance_source == "OWNER",
            notes=contact.notes,
            email_count=row.email_count,
            last_email_at=row.last_email_at,
        )


class ContactList(BaseModel):
    items: list[ContactResponse]


class ContactUpdate(BaseModel):
    """Only the fields that are sent change."""

    model_config = ConfigDict(extra="forbid")

    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)] = (
        Field(default="")
    )
    importance: Importance = Importance.NORMAL
    notes: Annotated[str, StringConstraints(strip_whitespace=True, max_length=4000)] | None = None
