import html
import uuid
from datetime import date
from http import HTTPStatus
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from fastapi.responses import HTMLResponse, RedirectResponse
from pydantic import AwareDatetime
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import (
    CurrentSessionDep,
    CurrentUserId,
    MailboxesDep,
    MailSyncDep,
    SessionDep,
    limit_questions,
)
from app.core.errors import AppError
from app.models import Priority, Provider
from app.repositories.emails import EmailFilter, EmailRow
from app.schemas.email import (
    DraftRequest,
    EmailDetail,
    EmailPage,
    EmailResponse,
    EmailUpdate,
    SyncResponse,
)
from app.services.auth import CurrentSession
from app.services.drafts import DraftService
from app.services.emails import EmailService
from app.services.mailboxes import Mailboxes

router = APIRouter(prefix="/gmail", tags=["gmail"])
outlook = APIRouter(prefix="/outlook", tags=["outlook"])

Limit = Annotated[int, Query(ge=1, le=100)]
Search = Annotated[str | None, Query(min_length=1, max_length=200)]
Cursor = Annotated[str | None, Query(max_length=200)]
State = Annotated[str, Query(max_length=200)]
Code = Annotated[str, Query(max_length=5000)]


def _page(status: int, title: str, detail: str) -> HTMLResponse:
    """Not a redirect, so that a problem stays readable. The link leads to the screens."""
    return HTMLResponse(
        f"<!doctype html><html lang=en><meta charset=utf-8><title>{html.escape(title)}</title>"
        f"<h1>{html.escape(title)}</h1><p>{html.escape(detail)}</p>"
        "<p><a href=/>Open Jarvis</a></p></html>",
        status_code=status,
        headers={
            "Cache-Control": "no-store",
            "Content-Security-Policy": "default-src 'none'; frame-ancestors 'none'",
            "Referrer-Policy": "no-referrer",
        },
    )


@router.get("/auth", summary="Go to Google to connect Gmail. Open this in the browser.")
async def connect(current: CurrentSessionDep, mailboxes: MailboxesDep) -> RedirectResponse:
    url = await mailboxes.start_connect(current, None)
    return RedirectResponse(url, HTTPStatus.SEE_OTHER, headers={"Cache-Control": "no-store"})


@router.get(
    "/allow-sending",
    summary="Go to Google to let Jarvis email the briefing to the owner. Open it in the browser.",
)
async def allow_sending(current: CurrentSessionDep, mailboxes: MailboxesDep) -> RedirectResponse:
    url = await mailboxes.start_connect(current, None, sending=True)
    return RedirectResponse(url, HTTPStatus.SEE_OTHER, headers={"Cache-Control": "no-store"})


@router.get("/callback", summary="Google returns here", include_in_schema=False)
async def finish_connecting(
    current: CurrentSessionDep, mailboxes: MailboxesDep, state: State = "", code: Code = ""
) -> HTMLResponse:
    return await _finish(current, mailboxes, Provider.GMAIL, state, code)


@outlook.get("/callback", summary="Microsoft returns here", include_in_schema=False)
async def finish_connecting_outlook(
    current: CurrentSessionDep, mailboxes: MailboxesDep, state: State = "", code: Code = ""
) -> HTMLResponse:
    return await _finish(current, mailboxes, Provider.OUTLOOK, state, code)


async def _finish(
    current: CurrentSession, mailboxes: Mailboxes, provider: Provider, state: str, code: str
) -> HTMLResponse:
    name = provider.capitalize()
    if not state or not code:
        return _page(400, f"{name} is not connected", "The permission was not given.")
    try:
        connected = await mailboxes.finish_connect(current, provider, state, code)
    except AppError as exc:
        return _page(exc.status, f"{name} is not connected", exc.detail)
    if connected.repeated:
        return _page(
            200,
            "This sign-in is already done",
            f"It worked the first time, for {connected.address}. Integrations and Settings show "
            "what is on now.",
        )
    if connected.sending:
        return _page(
            200,
            "The briefing will be emailed",
            f"Once a day to {connected.address}, and to nobody else. You can stop it in Settings.",
        )
    return _page(
        200,
        f"{name} is connected",
        f"{connected.address} is read-only. New mail appears within a few minutes.",
    )


@router.get("/emails", summary="Incoming mail, newest first")
async def list_emails(
    session: SessionDep,
    user_id: CurrentUserId,
    priority: Priority | None = None,
    requires_reply: Annotated[
        bool | None, Query(description="true leaves out mail that was already answered")
    ] = None,
    mailbox: Annotated[uuid.UUID | None, Query(description="Only this mailbox")] = None,
    sender: Search = None,
    q: Search = None,
    received_from: Annotated[AwareDatetime | None, Query(alias="from")] = None,
    received_to: Annotated[AwareDatetime | None, Query(alias="to")] = None,
    cursor: Cursor = None,
    limit: Limit = 25,
) -> EmailPage:
    chosen = EmailFilter(
        priority, requires_reply, sender, q, received_from, received_to, mailbox=mailbox
    )
    rows, next_cursor = await EmailService(session).page(user_id, chosen, cursor, limit)
    return EmailPage(items=[EmailResponse.from_row(row) for row in rows], next_cursor=next_cursor)


@router.get("/emails/{email_id}", summary="One email with its text")
async def get_email(
    email_id: uuid.UUID, session: SessionDep, user_id: CurrentUserId
) -> EmailDetail:
    return await _detail(session, user_id, await EmailService(session).get(email_id, user_id))


@router.patch("/emails/{email_id}", summary="Set the priority of an email in Jarvis")
async def update_email(
    email_id: uuid.UUID, body: EmailUpdate, session: SessionDep, user_id: CurrentUserId
) -> EmailDetail:
    row = await EmailService(session).set_priority(email_id, user_id, body.priority)
    return await _detail(session, user_id, row)


@router.post(
    "/emails/{email_id}/draft",
    status_code=HTTPStatus.ACCEPTED,
    dependencies=[Depends(limit_questions)],
    summary="Write a reply for the owner to copy. It appears in the email. Nothing is sent.",
)
async def draft_reply(
    email_id: uuid.UUID, body: DraftRequest, session: SessionDep, user_id: CurrentUserId
) -> EmailDetail:
    row = await DraftService(session).request(email_id, user_id, body.wish or None)
    return await _detail(session, user_id, row)


async def _detail(session: AsyncSession, user_id: uuid.UUID, row: EmailRow) -> EmailDetail:
    draft = await DraftService(session).get(row.email.id, user_id)
    return EmailDetail.with_draft(row, draft)


@router.get("/summaries", summary="Analysed mail, newest first")
async def list_summaries(
    session: SessionDep,
    user_id: CurrentUserId,
    priority: Priority | None = None,
    day: Annotated[
        date | None, Query(alias="date", description="A day in the owner's timezone")
    ] = None,
    cursor: Cursor = None,
    limit: Limit = 25,
) -> EmailPage:
    service = EmailService(session)
    start, end = await service.day(user_id, day) if day else (None, None)
    chosen = EmailFilter(
        priority=priority, received_from=start, received_to=end, only_analysed=True
    )
    rows, next_cursor = await service.page(user_id, chosen, cursor, limit)
    return EmailPage(items=[EmailResponse.from_row(row) for row in rows], next_cursor=next_cursor)


@router.post(
    "/sync", status_code=HTTPStatus.ACCEPTED, summary="Fetch new mail now, of all mailboxes"
)
async def sync(user_id: CurrentUserId, sync_service: MailSyncDep) -> SyncResponse:
    return SyncResponse(job_ids=await sync_service.request(user_id))
