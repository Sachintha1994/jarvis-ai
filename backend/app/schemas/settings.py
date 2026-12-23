from datetime import datetime, time
from typing import Literal

from pydantic import BaseModel, ConfigDict

from app.core.config import LLMProvider
from app.schemas.mailbox import MailboxState


class ModelStatus(BaseModel):
    provider: LLMProvider
    # The last time it was asked something. Empty when it never was.
    last_used_at: datetime | None
    last_model: str | None
    last_error: str | None


class IntegrationsResponse(BaseModel):
    mailboxes: list[MailboxState]
    # The mailbox in GMAIL_ADDRESS, connected or not. Empty when none is set.
    main_address: str
    # What the owner registers at Google and at Microsoft
    google_redirect_uri: str
    outlook_redirect_uri: str
    model: ModelStatus


class PreferencesResponse(BaseModel):
    briefing_enabled: bool
    briefing_time: time
    # Email the briefing to the mailbox in GMAIL_ADDRESS
    briefing_email: bool
    # The owner gave the permission at Google. Without it nothing can be sent.
    may_send: bool
    # Write a reply draft for new mail that needs one, without being asked
    draft_replies: bool
    keep_mail_days: int | None


class PreferencesUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    briefing_enabled: bool = True
    briefing_time: time = time(7)
    briefing_email: bool = False
    draft_replies: bool = True
    # Older mail is deleted from Jarvis, not from the mailbox
    keep_mail_days: Literal[90, 180, 365] | None = None
