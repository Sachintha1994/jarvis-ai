import uuid
from http import HTTPStatus
from typing import Annotated

from fastapi import APIRouter, Body
from fastapi.responses import RedirectResponse

from app.api.dependencies import CurrentSessionDep, CurrentUserId, MailboxesDep, MailSyncDep
from app.models import AccountStatus
from app.schemas.mailbox import DisconnectResponse, MailboxResponse, NewMailboxRequest

router = APIRouter(prefix="/mailboxes", tags=["mailboxes"])


@router.post(
    "",
    status_code=HTTPStatus.CREATED,
    summary="Add a mailbox, or replace its details. Gmail and Outlook need a sign-in next.",
)
async def add_mailbox(
    body: Annotated[NewMailboxRequest, Body()],
    user_id: CurrentUserId,
    mailboxes: MailboxesDep,
    sync: MailSyncDep,
) -> MailboxResponse:
    account = await mailboxes.add(user_id, body.details())
    if account.status == AccountStatus.ACTIVE:
        await sync.request(user_id)
    return MailboxResponse.from_account(account)


@router.get("/{mailbox_id}/sign-in", summary="Go to Google or Microsoft. Open it in the browser.")
async def sign_in(
    mailbox_id: uuid.UUID, current: CurrentSessionDep, mailboxes: MailboxesDep
) -> RedirectResponse:
    url = await mailboxes.start_connect(current, mailbox_id)
    return RedirectResponse(url, HTTPStatus.SEE_OTHER, headers={"Cache-Control": "no-store"})


@router.delete("/{mailbox_id}", summary="Stop reading it and delete its tokens and password")
async def disconnect(
    mailbox_id: uuid.UUID, user_id: CurrentUserId, mailboxes: MailboxesDep
) -> DisconnectResponse:
    return DisconnectResponse(confirmed=await mailboxes.disconnect(user_id, mailbox_id))
