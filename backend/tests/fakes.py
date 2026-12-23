import base64
import hashlib
import imaplib
import json
from collections.abc import Callable
from datetime import UTC, datetime
from email import message_from_bytes
from email.message import EmailMessage as Message
from email.policy import default
from typing import Any
from urllib.parse import parse_qsl

import httpx2
from pydantic import BaseModel

from app.integrations.llm.base import LLMResult, Prompt

URGENT = {"urgency": "URGENT", "reason": "Demo today", "follow_up": "Confirm the demo"}
ROUTINE = {"urgency": "ROUTINE", "reason": "Library news", "follow_up": None}
INVALID = None

type Answer = dict[str, Any] | Exception | None


class ScriptedLLM:
    """Gives the listed answers in order. None stands for an answer in the wrong format."""

    def __init__(self, *answers: Answer, tokens: int = 10) -> None:
        self.answers = list(answers)
        self.prompts: list[Prompt] = []
        self.tokens = tokens
        self.before_answer: Callable[[], None] = lambda: None

    async def generate[T: BaseModel](self, prompt: Prompt, schema: type[T]) -> LLMResult[T]:
        self.prompts.append(prompt)
        self.before_answer()
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return LLMResult(
            parsed=None if answer is None else schema.model_validate(answer),
            problem="urgency: missing" if answer is None else None,
            model="scripted",
            input_tokens=self.tokens,
            output_tokens=self.tokens,
        )


MAILBOX = "owner@gmail.example"
GMAIL_SCOPE = "https://www.googleapis.com/auth/gmail.readonly"
SEND_SCOPE = "openid https://www.googleapis.com/auth/gmail.send"


def gmail_message(
    message_id: str,
    *,
    sender: str = "Asha <asha@work.example>",
    to: str = MAILBOX,
    subject: str = "Hello",
    body: str = "A made-up message.",
    thread: str | None = None,
    labels: tuple[str, ...] = ("INBOX",),
    received: datetime | None = None,
) -> dict[str, Any]:
    """A message as the Gmail API returns it."""
    received = received or datetime.now(UTC)
    return {
        "id": message_id,
        "threadId": thread or message_id,
        "labelIds": list(labels),
        "snippet": body[:50],
        "internalDate": str(int(received.timestamp() * 1000)),
        "payload": {
            "mimeType": "text/plain",
            "headers": [
                {"name": "From", "value": sender},
                {"name": "To", "value": to},
                {"name": "Subject", "value": subject},
                {"name": "Content-Type", "value": 'text/plain; charset="UTF-8"'},
            ],
            "body": {"data": base64.urlsafe_b64encode(body.encode()).decode().rstrip("=")},
        },
    }


class FakeMicrosoft:
    """Microsoft's sign-in and Graph, as far as Jarvis uses them."""

    def __init__(self) -> None:
        self.account = "me@outlook.example"
        self.messages: list[dict[str, Any]] = []
        self.sent: list[dict[str, Any]] = []
        self.expired = False
        self.next_host = "https://graph.microsoft.com"

    def answer(self, request: httpx2.Request) -> httpx2.Response:
        path = request.url.path
        if path.endswith("/token"):
            form = dict(parse_qsl(request.content.decode()))
            assert "client_secret" not in form
            claims = base64.urlsafe_b64encode(json.dumps({"email": self.account}).encode())
            return httpx2.Response(
                200,
                json={
                    "access_token": "ms-access",
                    "refresh_token": "ms-refresh",
                    "expires_in": 3600,
                    "scope": "https://graph.microsoft.com/Mail.Read",
                    "id_token": f"x.{claims.decode().rstrip('=')}.x",
                },
            )
        assert request.method == "GET"  # Jarvis only reads
        assert request.headers["Authorization"] == "Bearer ms-access"
        if path.endswith("/delta"):
            folder = self.sent if "sentitems" in path else self.messages
            since = int(request.url.params.get("$deltatoken", 0))
            if since and self.expired:
                return httpx2.Response(410, json={})
            page, end = folder[since : since + 2], min(since + 2, len(folder))
            base = f"{self.next_host}{path}?$deltatoken={end}"
            link = "@odata.nextLink" if end < len(folder) else "@odata.deltaLink"
            # Graph also names messages that changed or are gone
            gone = {"id": "gone", "@removed": {"reason": "deleted"}}
            ids = [{"id": item["id"]} for item in page]
            return httpx2.Response(200, json={"value": [gone, *ids], link: base})
        for item in [*self.messages, *self.sent]:
            if path.endswith(item["id"]):
                return httpx2.Response(200, json=item)
        return httpx2.Response(404, json={})


class FakeImap:
    """A mail server with an inbox and a folder for sent mail."""

    def __init__(self) -> None:
        self.password = "app password"
        self.failure: Exception | None = None
        self.numbering = 7
        self.folders: dict[str, list[bytes]] = {"INBOX": [], '"Sent Items"': []}
        self.commands: list[str] = []
        self.capabilities = ("IMAP4REV1", "AUTH=PLAIN")
        self._open = ""

    def connect(self, host: str, port: int) -> Any:
        self.commands.append(f"CONNECT {host} {port}")
        if self.failure:
            raise self.failure
        return self

    def authenticate(self, _: str, answer: Callable[[bytes], bytes]) -> None:
        if answer(b"").split(b"\0")[2] != self.password.encode():
            raise imaplib.IMAP4.error("[AUTHENTICATIONFAILED] no")

    def logout(self) -> None:
        self.commands.append("LOGOUT")

    def select(self, folder: str, readonly: bool) -> tuple[str, list[bytes]]:
        assert readonly
        self._open = folder
        return "OK", [b"1"]

    def response(self, name: str) -> tuple[str, list[bytes]]:
        number = self.numbering if name == "UIDVALIDITY" else len(self.folders[self._open]) + 1
        return name, [str(number).encode()]

    def uid(self, command: str, *arguments: str) -> tuple[str, list[Any]]:
        self.commands.append(f"{command} {' '.join(arguments)}")
        mail = self.folders[self._open]
        if command == "SEARCH":
            first = int(arguments[1].split(":")[0]) if arguments[0] == "UID" else 1
            # A real server names the newest message for "*", however old it is
            numbers = range(first, len(mail) + 1) or range(len(mail), len(mail) + 1)
            return "OK", [" ".join(str(n) for n in numbers if n).encode()]
        assert "PEEK" in arguments[1]
        answer: list[Any] = []
        for number in map(int, arguments[0].split(",")):
            raw = mail[number - 1]
            if "HEADER.FIELDS" in arguments[1]:
                raw = next(line for line in raw.splitlines() if line.startswith(b"Message-ID"))
            day = f'INTERNALDATE "{datetime.now(UTC):%d-%b-%Y %H}:00:{number:02} +0000"'
            head = f"{number} (UID {number} {day} RFC822.SIZE {len(mail[number - 1])} BODY[] "
            answer += [(f"{head}{{{len(raw)}}}".encode(), raw), b")"]
        return "OK", answer

    def list(self) -> tuple[str, list[bytes]]:
        return "OK", [rb'(\HasNoChildren) "/" INBOX', rb'(\HasNoChildren \Sent) "/" "Sent Items"']


class FakeGoogle:
    """Google's sign-in and Gmail, as far as Jarvis uses them. Holds two-message pages."""

    def __init__(self) -> None:
        self.mailbox = MAILBOX
        self.scope = GMAIL_SCOPE
        self.messages: dict[str, dict[str, Any]] = {}
        self.history: list[tuple[int, str]] = []
        self.oldest_history = 0
        self.expires_in = 3600
        self.refresh_error: str | None = None
        self.unauthorized_once = False
        self.rate_limit_after: int | None = None
        self.challenge = ""
        self.revoked: list[str] = []
        # Emails that Jarvis sent, and what to answer instead of accepting one
        self.sent: list[Message] = []
        self.send_problem: int | Exception | None = None
        self.requests: list[httpx2.Request] = []
        self.microsoft = FakeMicrosoft()
        self.transport = httpx2.MockTransport(self._answer)

    def deliver(self, *messages: dict[str, Any]) -> None:
        for message in messages:
            self.messages[message["id"]] = message
            self.history.append((len(self.history) + 1, message["id"]))

    def calls(self, path_part: str) -> int:
        return sum(path_part in request.url.path for request in self.requests)

    def _answer(self, request: httpx2.Request) -> httpx2.Response:
        self.requests.append(request)
        path = request.url.path
        if "microsoft" in request.url.host:
            return self.microsoft.answer(request)
        form = dict(parse_qsl(request.content.decode())) if request.method == "POST" else {}
        if path == "/token":
            return self._token(form)
        if path == "/revoke":
            self.revoked.append(form["token"])
            return httpx2.Response(200, json={})
        if path.endswith("/messages/send"):
            return self._send(request)
        assert request.method == "GET"  # Otherwise Jarvis only reads
        if self.unauthorized_once:
            self.unauthorized_once = False
            return httpx2.Response(401, json={})
        return self._gmail(path.removeprefix("/gmail/v1/users/me"), dict(request.url.params))

    def _token(self, form: dict[str, str]) -> httpx2.Response:
        if form["grant_type"] == "authorization_code":
            digest = hashlib.sha256(form["code_verifier"].encode()).digest()
            if base64.urlsafe_b64encode(digest).decode().rstrip("=") != self.challenge:
                return httpx2.Response(400, json={"error": "invalid_grant"})
        elif self.refresh_error:
            return httpx2.Response(400, json={"error": self.refresh_error})
        answer = {
            "access_token": f"access-secret-{self.calls('/token')}",
            "expires_in": self.expires_in,
            "scope": self.scope,
        }
        if form["grant_type"] == "authorization_code":
            answer["refresh_token"] = "refresh-secret"
        if "openid" in self.scope:
            claims = base64.urlsafe_b64encode(json.dumps({"email": self.mailbox}).encode())
            answer["id_token"] = f"x.{claims.decode().rstrip('=')}.x"
        return httpx2.Response(200, json=answer)

    def _send(self, request: httpx2.Request) -> httpx2.Response:
        if isinstance(self.send_problem, Exception):
            raise self.send_problem
        if self.send_problem:
            return httpx2.Response(self.send_problem, json={})
        raw = json.loads(request.content)["raw"]
        self.sent.append(message_from_bytes(base64.urlsafe_b64decode(raw), policy=default))
        return httpx2.Response(200, json={"id": "sent-1"})

    def _gmail(self, path: str, params: dict[str, str]) -> httpx2.Response:
        start = int(params.get("pageToken", 0))
        more = {"nextPageToken": str(start + 2)}
        if path == "/profile":
            body = {"emailAddress": self.mailbox, "historyId": str(len(self.history))}
            return httpx2.Response(200, json=body)
        if path == "/messages":
            ids = list(reversed(self.messages))
            page = {"messages": [{"id": item} for item in ids[start : start + 2]]}
            return httpx2.Response(200, json=page | (more if start + 2 < len(ids) else {}))
        if path == "/history":
            since = int(params["startHistoryId"])
            if since < self.oldest_history:
                return httpx2.Response(404, json={})
            new = [item for number, item in self.history if number > since]
            changes = [{"messagesAdded": [{"message": {"id": i}}]} for i in new[start : start + 2]]
            answer = {"history": changes, "historyId": str(len(self.history))}
            return httpx2.Response(200, json=answer | (more if start + 2 < len(new) else {}))
        if self.rate_limit_after is not None:
            if self.rate_limit_after == 0:
                return httpx2.Response(429, json={})
            self.rate_limit_after -= 1
        message = self.messages.get(path.removeprefix("/messages/"))
        return httpx2.Response(200, json=message) if message else httpx2.Response(404, json={})
