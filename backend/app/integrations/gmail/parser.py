"""Turns a Gmail API message into plain values. Everything here is untrusted input."""

import base64
import binascii
import html
import re
import unicodedata
from collections import Counter
from dataclasses import dataclass
from datetime import UTC, datetime
from email.errors import HeaderParseError
from email.header import decode_header, make_header
from email.message import Message
from email.utils import getaddresses
from html.parser import HTMLParser
from typing import Any

MAX_BODY_CHARS = 100_000
MAX_HTML_CHARS = 2_000_000
MAX_PARTS = 200
UNKNOWN_ADDRESS = "unknown@invalid"

_SKIPPED_TAGS = {"head", "script", "style", "title", "template", "noscript", "svg"}
_BLOCK_TAGS = {
    "address", "article", "blockquote", "br", "dd", "div", "dl", "dt", "footer", "form",
    "h1", "h2", "h3", "h4", "h5", "h6", "header", "hr", "li", "ol", "p", "pre", "section",
    "table", "td", "th", "tr", "ul",
}  # fmt: skip
_VOID_TAGS = {
    "area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source",
    "track", "wbr",
}  # fmt: skip
_HIDDEN_STYLE = re.compile(
    r"display\s*:\s*none|visibility\s*:\s*hidden|opacity\s*:\s*0(?![.\d]*[1-9])"
    r"|font-size\s*:\s*0(?![.\d]*[1-9])",
    re.IGNORECASE,
)
# Joiners are part of normal Sinhala, Arabic and emoji text
_KEPT_FORMAT_CHARACTERS = {"\u200c", "\u200d"}


@dataclass(frozen=True)
class ParsedEmail:
    message_id: str
    thread_id: str
    sender_address: str
    sender_name: str
    recipients: list[str]
    subject: str
    snippet: str
    body: str
    labels: list[str]
    received_at: datetime


class _TextExtractor(HTMLParser):
    """Keeps only text a reader would see, so hidden instructions are dropped."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        # Open tags from the outermost hidden one inwards, and how many there are of each
        self._hidden_stack: list[str] = []
        self._hidden_count: Counter[str] = Counter()

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in _BLOCK_TAGS:
            self.parts.append("\n")
        if tag in _VOID_TAGS:
            return
        attributes = dict(attrs)
        hidden = (
            tag in _SKIPPED_TAGS
            or "hidden" in attributes
            or _HIDDEN_STYLE.search(attributes.get("style") or "") is not None
        )
        if hidden or self._hidden_stack:
            self._hidden_stack.append(tag)
            self._hidden_count[tag] += 1

    def handle_endtag(self, tag: str) -> None:
        if self._hidden_count[tag]:
            # Closes unclosed tags inside it as well
            closed = None
            while closed != tag:
                closed = self._hidden_stack.pop()
                self._hidden_count[closed] -= 1
        elif tag in _BLOCK_TAGS:
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        if not self._hidden_stack:
            self.parts.append(data)


def html_to_text(source: str) -> str:
    extractor = _TextExtractor()
    try:
        extractor.feed(source[:MAX_HTML_CHARS])
        extractor.close()
    except AssertionError:
        # The standard parser gives up on some broken markup. Keep what it read so far.
        pass
    return "".join(extractor.parts)


def clean_text(value: str) -> str:
    """Drop invisible characters, which can hide instructions and which PostgreSQL may
    refuse, and squeeze blank space."""
    visible = "".join(
        character
        for character in value.replace("\r\n", "\n").replace("\r", "\n")
        if character in "\n\t"
        or character in _KEPT_FORMAT_CHARACTERS
        or unicodedata.category(character) not in {"Cc", "Cf", "Cs", "Co", "Cn"}
    )
    lines = [re.sub(r"[^\S\n]+", " ", line).strip() for line in visible.split("\n")]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


def _decode_header(value: str) -> str:
    try:
        decoded = str(make_header(decode_header(value)))
    except (HeaderParseError, LookupError, ValueError):
        decoded = value
    return " ".join(clean_text(decoded).split())


def _decode_body(part: dict[str, Any], content_type: str) -> str:
    data = part.get("body", {}).get("data", "")
    try:
        raw = base64.urlsafe_b64decode(data + "=" * (-len(data) % 4))
    except (binascii.Error, ValueError):
        return ""
    header = Message()
    header["Content-Type"] = content_type
    charset = header.get_content_charset() or "utf-8"
    # Gmail may already have converted the text to UTF-8, so that is tried first. Encodings
    # that switch with escape codes look like valid UTF-8 and need their own name.
    order = [charset, "utf-8"] if b"\x1b" in raw else ["utf-8", charset]
    for name in order:
        try:
            return raw.decode(name)
        except (LookupError, UnicodeDecodeError):
            continue
    return raw.decode("utf-8", errors="replace")


def _headers(part: dict[str, Any]) -> dict[str, str]:
    """The first of each name, because a repeated one may be forged."""
    found: dict[str, str] = {}
    for header in part.get("headers", []):
        found.setdefault(header["name"].lower(), header["value"])
    return found


def _extract_body(payload: dict[str, Any]) -> str:
    plain: list[str] = []
    rich: list[str] = []
    waiting = [payload]
    for _ in range(MAX_PARTS):
        if not waiting:
            break
        part = waiting.pop(0)
        waiting = part.get("parts", []) + waiting
        kind = part.get("mimeType", "")
        if part.get("filename") or kind not in {"text/plain", "text/html"}:
            continue
        text = _decode_body(part, _headers(part).get("content-type", kind))
        if kind == "text/plain":
            plain.append(text)
        else:
            rich.append(html_to_text(text))
    return clean_text("\n".join(plain)) or clean_text("\n".join(rich))


def _addresses(value: str) -> list[tuple[str, str]]:
    pairs = getaddresses([" ".join(value.split())])
    return [
        (_decode_header(name), clean_text(address).lower())
        for name, address in pairs
        if "@" in address
    ]


def parse_message(message: dict[str, Any]) -> ParsedEmail:
    payload = message.get("payload", {})
    headers = _headers(payload)
    [(name, address)] = _addresses(headers.get("from", ""))[:1] or [("", UNKNOWN_ADDRESS)]
    snippet = clean_text(html.unescape(message.get("snippet", "")))
    recipients = _addresses(", ".join(filter(None, (headers.get("to"), headers.get("cc")))))
    return ParsedEmail(
        message_id=message["id"],
        thread_id=message["threadId"],
        sender_address=address,
        sender_name=name or address,
        recipients=list(dict.fromkeys(item for _, item in recipients))[:200],
        subject=_decode_header(headers.get("subject", ""))[:1000],
        snippet=snippet,
        body=(_extract_body(payload) or snippet)[:MAX_BODY_CHARS],
        labels=list(message.get("labelIds", [])),
        received_at=datetime.fromtimestamp(int(message["internalDate"]) / 1000, UTC),
    )
