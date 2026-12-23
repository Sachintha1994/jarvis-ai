import uuid
from typing import Annotated

from fastapi import APIRouter, Query

from app.api.dependencies import CurrentUserId, SessionDep
from app.schemas.contact import ContactList, ContactResponse, ContactUpdate
from app.services.contacts import ContactService

router = APIRouter(prefix="/contacts", tags=["contacts"])


@router.get("", summary="Everyone who wrote to the owner, important people first")
async def list_contacts(
    session: SessionDep,
    user_id: CurrentUserId,
    q: Annotated[str | None, Query(min_length=1, max_length=200)] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 100,
) -> ContactList:
    rows = await ContactService(session).list(user_id, q, limit)
    return ContactList(items=[ContactResponse.from_row(row) for row in rows])


@router.patch("/{contact_id}")
async def update_contact(
    contact_id: uuid.UUID, body: ContactUpdate, session: SessionDep, user_id: CurrentUserId
) -> ContactResponse:
    changes = body.model_dump(exclude_unset=True)
    return ContactResponse.from_row(
        await ContactService(session).update(contact_id, user_id, changes)
    )
