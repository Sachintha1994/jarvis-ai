from typing import Annotated, Literal

from pydantic import BaseModel

from app.agents.email.schemas import shorten_to


class AssistantAnswer(BaseModel):
    """One step of the assistant. The code decides what comes of it."""

    # Models write the fields in this order, so the reply can follow from the action

    # Words to look for in all mail, before answering
    search: Annotated[str | None, shorten_to(200)] = None
    action: Literal["NONE", "CREATE_TASK", "COMPLETE_TASK", "SAVE_NOTE"] = "NONE"
    action_text: Annotated[str | None, shorten_to(300)] = None
    action_due: str | None = None
    action_task: str | None = None
    reply: Annotated[str, shorten_to(3000)] = ""
    # Labels such as "mail-1a2b3c4d"
    sources: list[str] = []
