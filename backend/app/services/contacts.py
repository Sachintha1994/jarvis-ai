import uuid
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import NotFoundError
from app.models import ImportanceSource
from app.repositories.contacts import ContactRepository, ContactRow


class ContactService:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session
        self._contacts = ContactRepository(session)

    async def list(self, user_id: uuid.UUID, q: str | None, limit: int) -> list[ContactRow]:
        return await self._contacts.list(user_id, limit, q)

    async def update(
        self, contact_id: uuid.UUID, user_id: uuid.UUID, changes: dict[str, Any]
    ) -> ContactRow:
        contact = await self._contacts.get(contact_id, user_id)
        if contact is None:
            raise NotFoundError("Contact not found")
        if "name" in changes:
            contact.display_name = changes["name"]
        if "notes" in changes:
            contact.notes = changes["notes"] or None
        if "importance" in changes:
            contact.importance = changes["importance"]
            # From now on the owner's choice, which reading mail does not change
            contact.importance_source = ImportanceSource.OWNER
        await self._session.commit()
        rows = await self._contacts.list(user_id, 1, contact_id=contact_id)
        if not rows:
            raise NotFoundError("Contact not found")
        return rows[0]
