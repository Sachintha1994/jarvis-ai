from pydantic import BaseModel

from app.schemas.dashboard import CategoryCount, Counts, DayCount, SenderCount
from app.schemas.email import EmailResponse
from app.schemas.mailbox import MailboxFigures


class OverviewResponse(BaseModel):
    timezone: str
    # Every connected mailbox, also when the figures below are about one of them
    mailboxes: list[MailboxFigures]
    counts: Counts
    days: list[DayCount]
    categories: list[CategoryCount]
    senders: list[SenderCount]
    attention: list[EmailResponse]
    deadlines: list[EmailResponse]
