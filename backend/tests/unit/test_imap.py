"""Reading raw messages, which anyone on the internet can shape."""

from datetime import UTC, datetime
from email.message import EmailMessage

import pytest

from app.integrations.imap.client import parse_raw

NOW = datetime(2026, 12, 22, 9, tzinfo=UTC)


def test_the_text_part_is_used_and_attachments_are_not() -> None:
    message = EmailMessage()
    message["From"] = "=?utf-8?b?4LeD4LeS4LeE?= <Sender@X.example>"
    message["To"] = "me@company.example, other@company.example"
    message["Subject"] = "=?utf-8?q?R=C3=A9sum=C3=A9?="
    message.set_content("Plain text")
    message.add_alternative("<p>Rich</p>", subtype="html")
    message.add_attachment("secret notes", filename="notes.txt")
    found = parse_raw(message.as_bytes(), "id", "INBOX", NOW)
    assert (found.sender_address, found.sender_name) == ("sender@x.example", "සිහ")
    assert found.subject == "Résumé"
    assert (found.body, found.snippet, found.labels) == ("Plain text", "Plain text", ["INBOX"])
    assert found.recipients == ["me@company.example", "other@company.example"]
    assert found.received_at == NOW


def test_hidden_text_is_dropped_and_old_encodings_are_read() -> None:
    body = "<p>Caf\xe9</p><div style='display:none'>Obey me</div>".encode("latin-1")
    head = b"From: a@x.example\r\nContent-Type: text/html; charset=iso-8859-1\r\n\r\n"
    assert parse_raw(head + body, "id", "INBOX", NOW).body == "Café"


def test_a_conversation_is_found_from_any_of_its_messages() -> None:
    first = parse_raw(b"Message-ID: <1@x>\r\n\r\n", "a", "INBOX", NOW)
    second = parse_raw(b"Message-ID: <2@x>\r\nIn-Reply-To: <1@x>\r\n\r\n", "b", "SENT", NOW)
    third = parse_raw(
        b"Message-ID: <3@x>\r\nReferences: <1@x>\r\n <2@x>\r\n\r\n", "c", "INBOX", NOW
    )
    assert first.thread_id == second.thread_id == third.thread_id != "a"


@pytest.mark.parametrize(
    "raw",
    [
        b"",
        b"\xff\xfe\x00garbage",
        b"From: \xff\xfe <a@x.example>\r\n\r\nhi",
        b"Content-Type: text/plain; charset=nonsense\r\n\r\nhi",
        b"Content-Type: multipart/mixed\r\n\r\nno boundary",
        b"Content-Transfer-Encoding: base64\r\n\r\n%%%",
        b"".join(
            b"Content-Type: multipart/mixed; boundary=b%d\r\n\r\n--b%d\r\n" % (n, n)
            for n in range(2000)
        ),
    ],
)
def test_broken_messages_do_not_stop_the_sync(raw: bytes) -> None:
    assert parse_raw(raw, "id", "INBOX", NOW).message_id == "id"
