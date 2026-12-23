from datetime import date

from pydantic import BaseModel

from app.schemas.email import SenderResponse


class Counts(BaseModel):
    """Incoming mail of the period. `test_only` was handled by the sample client, so no
    model has read it."""

    total: int
    today: int
    urgent: int
    important: int
    needs_reply: int
    analysed: int
    waiting: int
    failed: int
    test_only: int


class DayCount(BaseModel):
    day: date
    count: int


class CategoryCount(BaseModel):
    category: str
    count: int


class SenderCount(BaseModel):
    sender: SenderResponse
    count: int
