"""What every kind of mailbox has in common. A mailbox is only ever read."""

import base64
import json
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, Protocol

import httpx2

from app.core.errors import DeferJobError, JobError, PermanentJobError
from app.integrations.gmail.parser import ParsedEmail

# A mailbox that was just added, or whose bookmark is too old, starts with this many
FIRST_SYNC_LIMIT = 500


class MailUnavailableError(JobError):
    code = "mail_service_unavailable"


class MailRefusedError(PermanentJobError):
    """The code or token is no longer accepted, or the settings are wrong."""

    code = "mail_service_refused"

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


class MailRateLimitError(DeferJobError):
    code = "mail_rate_limit"


class MailUnauthorizedError(JobError):
    """The access token stopped working early. A new one may help."""

    code = "mail_unauthorized"


class MailSource(Protocol):
    async def find_new(self, cursor: str | None, days: int) -> tuple[list[str], str]:
        """IDs of the messages since the bookmark, and the new bookmark. Without a usable
        bookmark, the messages of the last days."""

    async def message(self, message_id: str) -> ParsedEmail | None:
        """None when it has been deleted, or is not mail to read."""


@dataclass(frozen=True, repr=False)
class Tokens:
    access_token: str
    refresh_token: str | None
    scopes: str
    expires_at: datetime
    id_token: str | None = None


def open_mail_http(transport: httpx2.AsyncBaseTransport | None = None) -> httpx2.AsyncClient:
    return httpx2.AsyncClient(transport=transport, timeout=30)


async def request_tokens(http: httpx2.AsyncClient, url: str, form: dict[str, str]) -> Tokens:
    """Ask an OAuth 2.0 token endpoint."""
    try:
        response = await http.post(url, data=form)
    except httpx2.TransportError as exc:
        raise MailUnavailableError(type(exc).__name__) from exc
    if response.status_code == 429 or response.is_server_error:
        raise MailUnavailableError(str(response.status_code))
    try:
        answer: dict[str, Any] = response.json()
    except ValueError as exc:
        raise MailUnavailableError("unreadable answer") from exc
    if not response.is_success:
        raise MailRefusedError(str(answer.get("error", "unknown"))[:100])
    return Tokens(
        access_token=answer["access_token"],
        refresh_token=answer.get("refresh_token"),
        scopes=answer.get("scope", ""),
        expires_at=datetime.now(UTC) + timedelta(seconds=int(answer["expires_in"])),
        id_token=answer.get("id_token"),
    )


def signed_in_as(tokens: Tokens, *claims: str) -> list[str]:
    """The names of the account that signed in. The ID token came straight from the provider
    over TLS, so its signature adds nothing."""
    try:
        body = (tokens.id_token or "").split(".")[1]
        found = json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)))
        names = [found.get(claim) for claim in claims]
    except (IndexError, ValueError, AttributeError) as exc:
        raise MailRefusedError("no_address") from exc
    return list(dict.fromkeys(str(name).lower() for name in names if name))
