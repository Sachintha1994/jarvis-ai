"""Any mailbox that speaks IMAP, such as Yahoo or a company's own mail server.

IMAP has no read-only password. Jarvis therefore opens every folder with EXAMINE, which lets
the server refuse changes, and fetches with PEEK, so mail is not even marked as read.
"""

import asyncio
import base64
import hashlib
import imaplib
import json
import re
import ssl
import time
from collections.abc import Callable, Iterator
from contextlib import suppress
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from email.errors import MessageError
from email.message import Message
from email.parser import BytesHeaderParser, BytesParser
from itertools import batched
from typing import Any

from app.core.errors import PermanentJobError
from app.integrations.gmail.parser import ParsedEmail, parse_message
from app.integrations.mail import FIRST_SYNC_LIMIT, MailUnavailableError

TIMEOUT_SECONDS = 20
MAX_MESSAGE_BYTES = 5_000_000
SNIPPET_CHARS = 200
MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
SENT_NAMES = {"sent", "sent items", "sent mail", "sent messages", "inbox.sent", "inbox/sent"}

_FOLDER = re.compile(rb'\((?P<flags>[^)]*)\) (?:"(?:[^"\\]|\\.)*"|NIL) (?P<name>.+)')
_SAFE_NAME = re.compile(r'"(?:[^"\\\r\n]|\\["\\])+"|[^\s"\\(){}%*\x00-\x1f]+')
_TEMPORARY = re.compile(r"\[(UNAVAILABLE|INUSE|LIMIT|SERVERBUG|CONTACTADMIN)\]", re.IGNORECASE)


class PasswordRefusedError(PermanentJobError):
    code = "mail_password_refused"


class CertificateError(PermanentJobError):
    """The server could not prove who it is, so it does not get the password."""

    code = "mail_certificate"


@dataclass(frozen=True)
class ImapServer:
    host: str
    port: int
    username: str


type Connect = Callable[[str, int], imaplib.IMAP4]


def connect_with_tls(host: str, port: int) -> imaplib.IMAP4:
    context = ssl.create_default_context()
    return imaplib.IMAP4_SSL(host, port, ssl_context=context, timeout=TIMEOUT_SECONDS)


class ImapClient:
    """Python's IMAP client blocks, so each step runs in a thread. One step at a time."""

    def __init__(self, connection: imaplib.IMAP4) -> None:
        self._connection = connection
        self._folder: str | None = None
        self._numbering = 0
        self._next_number = 0
        # Where each message was found
        self._places: dict[str, tuple[str, str, int]] = {}

    @classmethod
    async def open(
        cls, server: ImapServer, password: str, connect: Connect = connect_with_tls
    ) -> "ImapClient":
        return cls(await asyncio.to_thread(_log_in, server, password, connect))

    async def close(self) -> None:
        def log_out() -> None:
            with suppress(imaplib.IMAP4.error, OSError):
                self._connection.logout()

        await asyncio.to_thread(log_out)

    async def check(self) -> None:
        """Whether the inbox can be read."""
        await self._run(lambda: self._open_folder("INBOX"))

    async def find_new(self, cursor: str | None, days: int) -> tuple[list[str], str]:
        return await self._run(lambda: self._find_new(cursor, days))

    async def message(self, message_id: str) -> ParsedEmail | None:
        return await self._run(lambda: self._message(message_id))

    @staticmethod
    async def _run[T](step: Callable[[], T]) -> T:
        try:
            return await asyncio.to_thread(step)
        except (imaplib.IMAP4.error, OSError) as exc:
            raise MailUnavailableError(type(exc).__name__) from exc

    def _find_new(self, cursor: str | None, days: int) -> tuple[list[str], str]:
        """The bookmark holds the numbering and the last number of each folder."""
        before: dict[str, list[int]] = json.loads(cursor) if cursor else {}
        after: dict[str, list[int]] = {}
        found: list[str] = []
        for label, folder in self._folders().items():
            numbering, last = self._open_folder(folder), 0
            old_numbering, old_last = before.get(label, [0, 0])
            if label in before and old_numbering == numbering:
                # "*" names the newest message even when it is older than the bookmark
                numbers = self._search("UID", f"{old_last + 1}:*")
                numbers, last = [n for n in numbers if n > old_last], old_last
            else:
                # A day more, because the server compares dates in its own timezone
                since = datetime.now(UTC) - timedelta(days=days + 1)
                numbers = self._search(
                    "SINCE", f"{since.day}-{MONTHS[since.month - 1]}-{since.year}"
                )[-FIRST_SYNC_LIMIT:]
                last = max(self._next_number - 1, 0)
            after[label] = [numbering, max([last, *numbers])]
            newest_first = reversed(numbers)
            for batch in batched(newest_first, 100, strict=False):
                names = self._names(label, batch)
                self._places |= {name: (label, folder, n) for n, name in names.items()}
                found += [names[n] for n in batch if n in names]
        return found, json.dumps(after)

    def _folders(self) -> dict[str, str]:
        """The inbox, and the folder with the owner's own mail when there is one."""
        folders = {"INBOX": "INBOX"}
        _, answer = self._connection.list()
        named = None
        for line in answer:
            match = _FOLDER.fullmatch(line) if isinstance(line, bytes) else None
            if match is None:
                continue
            name = match["name"].decode("ascii", "replace")
            if not _SAFE_NAME.fullmatch(name) or b"\\noselect" in match["flags"].lower():
                continue
            if b"\\sent" in match["flags"].lower().split():
                return folders | {"SENT": name}
            if name.strip('"').lower() in SENT_NAMES:
                named = name
        return folders | ({"SENT": named} if named else {})

    def _open_folder(self, folder: str) -> int:
        """Open it for reading only. Returns the server's numbering of the folder."""
        if self._folder != folder:
            self._folder = None
            status, answer = self._connection.select(folder, readonly=True)
            if status != "OK":
                raise imaplib.IMAP4.error(f"cannot open: {answer!r}")
            self._folder = folder
            self._numbering = self._number("UIDVALIDITY")
            self._next_number = self._number("UIDNEXT")
        return self._numbering

    def _number(self, name: str) -> int:
        _, answer = self._connection.response(name)
        value = answer[0] if answer else None
        return int(value) if isinstance(value, bytes) and value.isdigit() else 0

    def _search(self, *criteria: str) -> list[int]:
        answer = self._command("SEARCH", *criteria)
        words = b" ".join(line for line in answer if isinstance(line, bytes)).split()
        return sorted({int(word) for word in words if word.isdigit()})

    def _names(self, label: str, numbers: tuple[int, ...]) -> dict[int, str]:
        """A name for each message that survives a new numbering. It includes the arrival time
        and size from the server, so a stranger cannot copy it to hide another message."""
        answer = self._command(
            "FETCH",
            ",".join(map(str, numbers)),
            "(UID INTERNALDATE RFC822.SIZE BODY.PEEK[HEADER.FIELDS (MESSAGE-ID)])",
        )
        names = {}
        for facts, content in _items(answer):
            number, size = _fact(rb"UID (\d+)", facts), _fact(rb"RFC822\.SIZE (\d+)", facts)
            arrived = _fact(rb'INTERNALDATE "([^"]*)"', facts)
            if number:
                parts = [label.encode(), arrived, size, b" ".join(content.split())]
                names[int(number)] = _digest(b"|".join(parts))
        return names

    def _message(self, message_id: str) -> ParsedEmail | None:
        label, folder, number = self._places[message_id]
        self._open_folder(folder)
        answer = self._command(
            "FETCH", str(number), f"(UID INTERNALDATE BODY.PEEK[]<0.{MAX_MESSAGE_BYTES}>)"
        )
        for facts, content in _items(answer):
            if _fact(rb"UID (\d+)", facts) == str(number).encode() and content:
                moment = imaplib.Internaldate2tuple(facts)
                received = datetime.fromtimestamp(time.mktime(moment), UTC) if moment else None
                return parse_raw(content, message_id, label, received or datetime.now(UTC))
        return None

    def _command(self, command: str, *arguments: str) -> list[Any]:
        status, answer = self._connection.uid(command, *arguments)
        if status != "OK":
            raise imaplib.IMAP4.error(f"{command} refused")
        return answer


def _log_in(server: ImapServer, password: str, connect: Connect) -> imaplib.IMAP4:
    try:
        connection = connect(server.host, server.port)
    except ssl.SSLCertVerificationError as exc:
        raise CertificateError from exc
    except (imaplib.IMAP4.error, OSError) as exc:
        raise MailUnavailableError(type(exc).__name__) from exc
    try:
        if "AUTH=PLAIN" in connection.capabilities:
            answer = f"\0{server.username}\0{password}".encode()
            connection.authenticate("PLAIN", lambda _: answer)
        else:
            connection.login(server.username, password)
    except (imaplib.IMAP4.abort, OSError) as exc:
        raise MailUnavailableError(type(exc).__name__) from exc
    except (imaplib.IMAP4.error, UnicodeEncodeError) as exc:
        with suppress(imaplib.IMAP4.error, OSError):
            connection.logout()
        if _TEMPORARY.search(str(exc)):
            raise MailUnavailableError("busy") from exc
        raise PasswordRefusedError from exc
    return connection


def _items(answer: list[Any]) -> Iterator[tuple[bytes, bytes]]:
    """The facts and the content of each fetched message. A fact may follow the content."""
    for place, item in enumerate(answer):
        if isinstance(item, tuple):
            following = answer[place + 1] if place + 1 < len(answer) else b""
            yield item[0] + (following if isinstance(following, bytes) else b""), item[1]
        elif isinstance(item, bytes) and b"INTERNALDATE" in item:
            yield item, b""


def _fact(pattern: bytes, facts: bytes) -> bytes:
    match = re.search(pattern, facts)
    return match[1] if match else b""


def _digest(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()[:40]


def parse_raw(raw: bytes, message_id: str, label: str, received_at: datetime) -> ParsedEmail:
    """Read a message as it travels between mail servers. It is brought into the shape of the
    Gmail API first, so that one parser handles all untrusted mail."""
    try:
        message = BytesParser().parsebytes(raw)
        payload = _payload(message)
    except (MessageError, ValueError, LookupError, RecursionError):
        # Broken on purpose or by accident. The headers still say who wrote what.
        message = BytesHeaderParser().parsebytes(raw)
        payload = {"mimeType": "", "headers": _headers(message)}
    parsed = parse_message(
        {
            "id": message_id,
            "threadId": _conversation(message) or message_id,
            "labelIds": [label],
            "internalDate": str(int(received_at.timestamp() * 1000)),
            "payload": payload,
        }
    )
    return replace(parsed, snippet=" ".join(parsed.body.split())[:SNIPPET_CHARS])


def _conversation(message: Message) -> str | None:
    """The first message of the conversation. Every later one names it."""
    for name in ("References", "In-Reply-To", "Message-ID"):
        if words := str(message.get(name, "")).split():
            return _digest(words[0].encode("utf-8", "replace"))
    return None


def _headers(message: Message) -> list[dict[str, str]]:
    return [{"name": name, "value": str(value)} for name, value in message.items()]


def _payload(message: Message) -> dict[str, Any]:
    kind = message.get_content_type()
    part: dict[str, Any] = {"mimeType": kind, "headers": _headers(message)}
    if message.is_multipart():
        if kind != "message/rfc822":
            # A forwarded message is an attachment, not what the sender wrote
            part["parts"] = [
                _payload(child) for child in message.get_payload() if isinstance(child, Message)
            ]
        return part
    attached = message.get_content_disposition() == "attachment"
    part["filename"] = message.get_filename() or ("attachment" if attached else "")
    if kind in {"text/plain", "text/html"} and not part["filename"]:
        content = message.get_payload(decode=True)
        data = content if isinstance(content, bytes) else b""
        part["body"] = {"data": base64.urlsafe_b64encode(data).decode()}
    return part
