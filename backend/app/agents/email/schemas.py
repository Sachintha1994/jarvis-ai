from typing import Annotated, Any, Literal

from pydantic import BaseModel, BeforeValidator, Field

from app.integrations.gmail.parser import clean_text
from app.models import Priority

MAX_ACTION_ITEMS = 5


def shorten_to(limit: int) -> BeforeValidator:
    """Cut a long answer instead of rejecting it."""

    def shorten(value: Any) -> Any:
        if not isinstance(value, str):
            return value
        text = clean_text(value)
        return text if len(text) <= limit else f"{text[: limit - 1]}…"

    return BeforeValidator(shorten)


def _first_items(value: Any) -> Any:
    if not isinstance(value, list):
        return value
    return [item for item in value if item != ""][:MAX_ACTION_ITEMS]


type Kind = Literal["BILL", "PERSON", "NOTICE", "OFFER", "NEWS"]


class EmailAnalysis(BaseModel):
    """The model's answer. Everything in it is a suggestion that the code checks."""

    # Models write the fields in this order, so describing the mail comes before judging it
    summary: Annotated[str, shorten_to(600), Field(min_length=1)]
    # Apart from the priority, so that an offer with a closing date does not look pressing
    kind: Kind = "NOTICE"
    priority: Priority
    requires_reply: bool
    action_items: Annotated[
        list[Annotated[str, shorten_to(300)]],
        BeforeValidator(_first_items),
        # Tells the model when to stop. More than this is cut, not rejected.
        Field(json_schema_extra={"maxItems": MAX_ACTION_ITEMS}),
    ]
    # The words first, then the date they mean
    deadline_text: str | None = None
    deadline: str | None = None
