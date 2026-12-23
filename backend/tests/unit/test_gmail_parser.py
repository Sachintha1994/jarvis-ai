import base64
import time
from typing import Any

import pytest

from app.integrations.gmail.parser import clean_text, html_to_text, parse_message
from tests.fakes import gmail_message


def part(kind: str, raw: bytes, charset: str = "utf-8", filename: str = "") -> dict[str, Any]:
    return {
        "mimeType": kind,
        "filename": filename,
        "headers": [{"name": "Content-Type", "value": f"{kind}; charset={charset}"}],
        "body": {"data": base64.urlsafe_b64encode(raw).decode().rstrip("=")},
    }


def parse_parts(*parts: dict[str, Any]) -> str:
    message = gmail_message("m1", body="snippet text")
    message["payload"] |= {"mimeType": "multipart/mixed", "body": {}, "parts": list(parts)}
    return parse_message(message).body


def test_plain_text_is_preferred_and_attachments_are_ignored() -> None:
    nested = {
        "mimeType": "multipart/alternative",
        "parts": [part("text/plain", b"Plain"), part("text/html", b"<p>Rich</p>")],
    }
    assert parse_parts(nested, part("text/plain", b"attached", filename="notes.txt")) == "Plain"


def test_html_is_used_when_there_is_no_plain_text() -> None:
    page = b"<html><head><title>T</title></head><p>Hello&nbsp;there</p><p>Bye<br>now</p>"
    assert parse_parts(part("text/plain", b" \n"), part("text/html", page)) == (
        "Hello there\n\nBye\nnow"
    )


def test_a_message_without_text_falls_back_to_the_snippet() -> None:
    assert parse_parts(part("application/pdf", b"%PDF", filename="a.pdf")) == "snippet text"


@pytest.mark.parametrize(
    "hidden",
    [
        "<div style='display: none'>SECRET</div>",
        "<span style='font-size:0px'>SECRET</span>",
        "<p hidden>SECRET <b>SECRET</b></p>",
        "<div style='VISIBILITY:hidden'><p>SECRET<p>SECRET</div>",
        "<script>SECRET</script><style>SECRET</style><!-- SECRET -->",
        "<span style='opacity:0'>SECRET<br>SECRET</span>",
    ],
)
def test_text_that_a_reader_cannot_see_is_dropped(hidden: str) -> None:
    text = html_to_text(f"<p>Before</p>{hidden}<p>After</p>")
    assert "SECRET" not in text
    assert "Before" in text
    assert "After" in text


def test_visible_small_values_are_kept() -> None:
    assert "seen" in html_to_text("<p style='opacity:0.9;font-size:0.8em'>seen</p>")


def test_invisible_characters_are_removed_but_sinhala_survives() -> None:
    assert clean_text("a\u200bb\x00c\u202ed\U000e0041") == "abcd"
    assert clean_text("ශ්\u200dරී ලංකාව") == "ශ්\u200dරී ලංකාව"


@pytest.mark.parametrize(
    ("text", "charset"),
    [("café", "iso-8859-1"), ("こんにちは", "iso-2022-jp"), ("වාර්තාව", "utf-8"), ("x", "nonsense")],
)
def test_character_sets(text: str, charset: str) -> None:
    raw = text.encode("ascii" if charset == "nonsense" else charset)
    assert parse_parts(part("text/plain", raw, charset)) == text


def test_headers_are_decoded() -> None:
    parsed = parse_message(
        gmail_message(
            "m1",
            sender='"=?utf-8?b?4LaG4LeB4LeP?=" <Asha@Work.Example>',
            to="One <ONE@a.example>, two@b.example",
            subject="=?utf-8?q?Caf=C3=A9?=\r\n  menu",
        )
    )
    assert parsed.sender_address == "asha@work.example"
    assert parsed.sender_name == "ආශා"
    assert parsed.recipients == ["one@a.example", "two@b.example"]
    assert parsed.subject == "Café menu"


@pytest.mark.parametrize("sender", ["", "no address", "<>", "=?bad?="])
def test_a_broken_sender_does_not_stop_the_message(sender: str) -> None:
    assert parse_message(gmail_message("m1", sender=sender)).sender_address == "unknown@invalid"


def test_the_body_is_limited() -> None:
    assert len(parse_message(gmail_message("m1", body="a" * 200_000)).body) == 100_000


@pytest.mark.parametrize(
    "broken",
    [
        "<![if !mso]><p>text</p><![endif]>",
        "<![",
        "<!-- text",
        "<p",
        "</",
        "<!doctype",
        "&#xD800;&#0;",
    ],
)
def test_broken_html_does_not_stop_the_message(broken: str) -> None:
    parse_parts(part("text/html", broken.encode()))


def test_hostile_nesting_is_read_quickly() -> None:
    started = time.perf_counter()
    html_to_text("<div hidden>" + "<b>" * 300_000 + "</i>" * 300_000)
    assert time.perf_counter() - started < 5
