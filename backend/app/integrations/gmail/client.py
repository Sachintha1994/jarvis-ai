"""The few read-only Gmail calls that Jarvis needs."""

from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Any

import httpx2

from app.core.logging import get_logger
from app.integrations.gmail.parser import ParsedEmail, parse_message
from app.integrations.mail import (
    FIRST_SYNC_LIMIT,
    MailRateLimitError,
    MailRefusedError,
    MailUnauthorizedError,
    MailUnavailableError,
)

logger = get_logger(__name__)

BASE_URL = "https://gmail.googleapis.com/gmail/v1/users/me"
PAGE_SIZE = 100


class HistoryExpiredError(Exception):
    """Gmail no longer has changes this old. A full sync is needed."""


@dataclass(frozen=True)
class Profile:
    email: str
    history_id: str


class GmailClient:
    def __init__(self, http: httpx2.AsyncClient, access_token: str) -> None:
        self._http = http
        self._headers = {"Authorization": f"Bearer {access_token}"}

    async def profile(self) -> Profile:
        answer = await self._get("/profile")
        if answer is None:
            raise MailRefusedError("mailbox_not_found")
        return Profile(answer["emailAddress"].lower(), str(answer["historyId"]))

    async def find_new(self, cursor: str | None, days: int) -> tuple[list[str], str]:
        if cursor is not None:
            try:
                return await self.added_since(cursor)
            except HistoryExpiredError:
                logger.info("gmail_history_expired")
        # Read first, so mail that arrives during the listing is found next time
        cursor = (await self.profile()).history_id
        message_ids: list[str] = []
        async for message_id in self.list_recent(days):
            message_ids.append(message_id)
            if len(message_ids) >= FIRST_SYNC_LIMIT:
                logger.warning("gmail_full_sync_limit", limit=FIRST_SYNC_LIMIT)
                break
        return message_ids, cursor

    async def list_recent(self, days: int) -> AsyncIterator[str]:
        """Message IDs, newest first. Gmail leaves out spam and trash."""
        params: dict[str, Any] = {
            "q": f"newer_than:{days}d -in:drafts -in:chats",
            "maxResults": PAGE_SIZE,
        }
        while True:
            answer = await self._get("/messages", params) or {}
            for message in answer.get("messages", []):
                yield message["id"]
            if "nextPageToken" not in answer:
                return
            params["pageToken"] = answer["nextPageToken"]

    async def added_since(self, history_id: str) -> tuple[list[str], str]:
        """IDs of messages added after `history_id`, and the new history ID."""
        params: dict[str, Any] = {
            "startHistoryId": history_id,
            "historyTypes": "messageAdded",
            "maxResults": PAGE_SIZE,
        }
        added: dict[str, None] = {}
        while True:
            answer = await self._get("/history", params)
            if answer is None:
                raise HistoryExpiredError
            for change in answer.get("history", []):
                for item in change.get("messagesAdded", []):
                    added[item["message"]["id"]] = None
            if "nextPageToken" not in answer:
                return list(added), str(answer["historyId"])
            params["pageToken"] = answer["nextPageToken"]

    async def message(self, message_id: str) -> ParsedEmail | None:
        message = await self._get(f"/messages/{message_id}", {"format": "full"})
        return parse_message(message) if message else None

    async def _get(self, path: str, params: dict[str, Any] | None = None) -> dict[str, Any] | None:
        try:
            response = await self._http.get(
                f"{BASE_URL}{path}", params=params, headers=self._headers
            )
        except httpx2.TransportError as exc:
            raise MailUnavailableError(type(exc).__name__) from exc
        if response.status_code == 404:
            return None
        if response.status_code == 401:
            raise MailUnauthorizedError
        if response.status_code == 429 or (
            response.status_code == 403 and "ateLimitExceeded" in response.text
        ):
            raise MailRateLimitError(delay_seconds=60)
        if response.is_server_error:
            raise MailUnavailableError(str(response.status_code))
        if not response.is_success:
            raise MailRefusedError(f"http_{response.status_code}")
        answer: dict[str, Any] = response.json()
        return answer
