"""The few read-only Microsoft Graph calls that Jarvis needs."""

import json
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import quote

import httpx2

from app.integrations.gmail.parser import (
    MAX_BODY_CHARS,
    UNKNOWN_ADDRESS,
    ParsedEmail,
    clean_text,
    html_to_text,
)
from app.integrations.mail import (
    FIRST_SYNC_LIMIT,
    MailRateLimitError,
    MailRefusedError,
    MailUnauthorizedError,
    MailUnavailableError,
)

HOST = "https://graph.microsoft.com/"
BASE_URL = f"{HOST}v1.0/me"
FOLDERS = {"inbox": "INBOX", "sentitems": "SENT"}
FIELDS = (
    "subject,from,toRecipients,ccRecipients,receivedDateTime,conversationId,bodyPreview,body,"
    "isDraft"
)
GONE = 410


class OutlookClient:
    def __init__(self, http: httpx2.AsyncClient, access_token: str) -> None:
        self._http = http
        self._headers = {
            "Authorization": f"Bearer {access_token}",
            # IDs that stay the same when a message is moved
            "Prefer": 'IdType="ImmutableId", odata.maxpagesize=100',
        }
        self._labels: dict[str, str] = {}

    async def find_new(self, cursor: str | None, days: int) -> tuple[list[str], str]:
        """The bookmark holds one "delta link" for each folder."""
        links: dict[str, str] = json.loads(cursor) if cursor else {}
        found: list[str] = []
        for folder, label in FOLDERS.items():
            added = await self._follow(links[folder]) if folder in links else None
            if added is None:
                added = await self._follow(self._start(folder, days), FIRST_SYNC_LIMIT)
            if added is None:
                raise MailUnavailableError("no bookmark")
            ids, links[folder] = added
            self._labels |= dict.fromkeys(ids, label)
            found += ids
        return found, json.dumps(links)

    async def message(self, message_id: str) -> ParsedEmail | None:
        response = await self._get(
            f"{BASE_URL}/messages/{quote(message_id, safe='')}", {"$select": FIELDS}
        )
        if response is None or response.get("isDraft"):
            return None
        return self._parse(message_id, response)

    @staticmethod
    def _start(folder: str, days: int) -> str:
        since = datetime.now(UTC) - timedelta(days=days)
        query = httpx2.QueryParams(
            {
                "$select": "receivedDateTime",
                "$filter": f"receivedDateTime ge {since:%Y-%m-%dT%H:%M:%SZ}",
                "$orderby": "receivedDateTime desc",
            }
        )
        return f"{BASE_URL}/mailFolders/{folder}/messages/delta?{query}"

    async def _follow(self, url: str, limit: int | None = None) -> tuple[list[str], str] | None:
        """All pages of changes. None when the bookmark is too old."""
        ids: dict[str, None] = {}
        while True:
            answer = await self._get(url)
            if answer is None:
                return None
            for item in answer.get("value", []):
                if "@removed" not in item:
                    ids[item["id"]] = None
            if "@odata.deltaLink" in answer:
                return list(ids)[:limit], self._own(answer["@odata.deltaLink"])
            url = self._own(answer["@odata.nextLink"])

    @staticmethod
    def _own(url: str) -> str:
        """The access token goes to Microsoft Graph and nowhere else."""
        if not url.startswith(HOST):
            raise MailRefusedError("foreign_link")
        return url

    async def _get(self, url: str, params: dict[str, str] | None = None) -> dict[str, Any] | None:
        try:
            response = await self._http.get(url, params=params, headers=self._headers)
        except httpx2.TransportError as exc:
            raise MailUnavailableError(type(exc).__name__) from exc
        if response.status_code in {404, GONE} or "syncStateNotFound" in response.text[:500]:
            return None
        if response.status_code == 401:
            raise MailUnauthorizedError
        if response.status_code == 429:
            wait = response.headers.get("Retry-After", "")
            raise MailRateLimitError(min(int(wait), 3600) if wait.isdecimal() else 60)
        if response.is_server_error:
            raise MailUnavailableError(str(response.status_code))
        if not response.is_success:
            raise MailRefusedError(f"http_{response.status_code}")
        answer: dict[str, Any] = response.json()
        return answer

    def _parse(self, message_id: str, message: dict[str, Any]) -> ParsedEmail:
        [(name, address)] = _people([message.get("from")]) or [("", UNKNOWN_ADDRESS)]
        others = _people([*message.get("toRecipients", []), *message.get("ccRecipients", [])])
        body = message.get("body") or {}
        text = body.get("content") or ""
        if body.get("contentType") == "html":
            text = html_to_text(text)
        snippet = " ".join(clean_text(message.get("bodyPreview") or "").split())
        return ParsedEmail(
            message_id=message_id,
            thread_id=message.get("conversationId") or message_id,
            sender_address=address,
            sender_name=name or address,
            recipients=list(dict.fromkeys(item for _, item in others))[:200],
            subject=" ".join(clean_text(message.get("subject") or "").split())[:1000],
            snippet=snippet,
            body=(clean_text(text) or snippet)[:MAX_BODY_CHARS],
            labels=[self._labels.get(message_id, "INBOX")],
            received_at=datetime.fromisoformat(message["receivedDateTime"]),
        )


def _people(entries: list[dict[str, Any] | None]) -> list[tuple[str, str]]:
    people = [(entry or {}).get("emailAddress") or {} for entry in entries]
    return [
        (" ".join(clean_text(one.get("name") or "").split()), clean_text(one["address"]).lower())
        for one in people
        if one.get("address")
    ]
