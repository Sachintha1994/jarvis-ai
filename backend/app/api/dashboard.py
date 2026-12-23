import uuid
from dataclasses import asdict
from typing import Annotated

from fastapi import APIRouter, Query

from app.api.dependencies import CurrentUserId, SessionDep
from app.schemas.dashboard import CategoryCount, Counts, DayCount, SenderCount
from app.schemas.email import EmailResponse, SenderResponse
from app.schemas.mailbox import MailboxFigures, MailboxResponse
from app.schemas.overview import OverviewResponse
from app.services.dashboard import DashboardService

router = APIRouter(prefix="/dashboard", tags=["dashboard"])


@router.get("/overview", summary="The last 7 days at a glance")
async def overview(
    session: SessionDep,
    user_id: CurrentUserId,
    mailbox: Annotated[uuid.UUID | None, Query(description="Only this mailbox")] = None,
) -> OverviewResponse:
    found = await DashboardService(session).overview(user_id, mailbox)
    return OverviewResponse(
        timezone=found.timezone,
        mailboxes=[
            MailboxFigures(
                **MailboxResponse.from_account(account).model_dump(),
                counts=Counts(**asdict(counts)),
            )
            for account, counts in found.mailboxes
        ],
        counts=Counts(**asdict(found.counts)),
        days=[DayCount(day=day, count=count) for day, count in found.days],
        categories=[CategoryCount(category=name, count=count) for name, count in found.categories],
        senders=[
            SenderCount(
                sender=SenderResponse(name=sender.display_name, address=sender.address),
                count=count,
            )
            for sender, count in found.senders
        ],
        attention=[EmailResponse.from_row(row) for row in found.attention],
        deadlines=[EmailResponse.from_row(row) for row in found.deadlines],
    )
