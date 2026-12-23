"""Several mailboxes: more Gmail accounts, Outlook, and any server that speaks IMAP."""

import ssl
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest

from app.models import AuditLog, Briefing, ConnectedAccount, Email, Job, OAuthToken
from app.services.briefings import BRIEFING_JOB
from tests.fakes import MAILBOX, ScriptedLLM, gmail_message
from tests.integration.test_gmail import NORMAL, App, app

__all__ = ["app"]
pytestmark = pytest.mark.integration

API = "/api/v1"
CLIENT = str(uuid.uuid4())
GMAIL = {
    "provider": "GMAIL",
    "address": "Second@gmail.example",
    "client_id": "own-client",
    "client_secret": "own-secret",
}
OUTLOOK = {"provider": "OUTLOOK", "address": "me@outlook.example", "client_id": CLIENT}
IMAP = {
    "provider": "IMAP",
    "address": "me@company.example",
    "host": "mail.company.example",
    "password": "app password",
}


def raw(
    name: str, *, sender: str = "Nimal <nimal@work.example>", answers: str = "", text: str = "Hi"
) -> bytes:
    references = f"References: <{answers}@x>\r\n" if answers else ""
    return (
        f"Message-ID: <{name}@x>\r\n{references}From: {sender}\r\nTo: me@company.example\r\n"
        f"Subject: {name}\r\nContent-Type: text/plain; charset=utf-8\r\n\r\n{text}"
    ).encode()


def outlook(name: str, **changes: Any) -> dict[str, Any]:
    return {
        "id": name,
        "subject": name,
        "from": {"emailAddress": {"name": "Asha", "address": "Asha@Work.example"}},
        "toRecipients": [{"emailAddress": {"name": "Me", "address": "me@outlook.example"}}],
        "receivedDateTime": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "conversationId": name,
        "bodyPreview": "Visible",
        "body": {
            "contentType": "html",
            "content": "<p>Visible</p><p style='display:none'>Secret order</p>",
        },
        "isDraft": False,
    } | changes


async def add(app: App, details: dict[str, Any], status: int = 201) -> dict[str, Any]:
    response = await app.browser.post(f"{API}/mailboxes", json=details)
    assert response.status_code == status, response.text
    body: dict[str, Any] = response.json()
    return body


async def connect_outlook(app: App) -> httpx.Response:
    mailbox = await add(app, OUTLOOK)
    redirect = await app.browser.get(f"{API}/mailboxes/{mailbox['id']}/sign-in")
    assert redirect.status_code == 303
    query = parse_qs(urlsplit(redirect.headers["location"]).query)
    assert "Mail.Read" in query["scope"][0] and "ReadWrite" not in query["scope"][0]
    params = {"state": query["state"][0], "code": "one-time-code"}
    return await app.browser.get(f"{API}/outlook/callback", params=params)


async def overview(app: App, **params: str) -> dict[str, Any]:
    response = await app.browser.get(f"{API}/dashboard/overview", params=params)
    body: dict[str, Any] = response.json()
    return body


# Another Gmail


async def test_another_gmail_uses_its_own_google_project(app: App) -> None:
    await app.connect()
    mailbox = await add(app, GMAIL)
    assert (mailbox["address"], mailbox["status"]) == ("second@gmail.example", "NEEDS_REAUTH")
    assert "secret" not in str(mailbox)
    app.google.mailbox = "second@gmail.example"
    app.google.requests.clear()
    path = f"{API}/mailboxes/{mailbox['id']}/sign-in"
    location = (await app.browser.get(path)).headers["location"]
    query = parse_qs(urlsplit(location).query)
    assert (query["client_id"], query["login_hint"]) == (["own-client"], ["second@gmail.example"])
    assert query["scope"] == ["https://www.googleapis.com/auth/gmail.readonly"]
    assert "Gmail is connected" in (await app.connect(path)).text
    form = parse_qs(app.google.requests[0].content.decode())
    assert (form["client_id"], form["client_secret"]) == (["own-client"], ["own-secret"])

    app.google.deliver(gmail_message("a"))
    await app.sync()
    # The made-up Google gives both mailboxes the same message. Each keeps its own copy.
    assert sorted(item["mailbox"] for item in await app.emails()) == [
        MAILBOX,
        "second@gmail.example",
    ]
    assert [item["mailbox"] for item in await app.emails(mailbox=mailbox["id"])] == [
        "second@gmail.example"
    ]


async def test_another_account_than_the_added_one_is_refused(app: App) -> None:
    mailbox = await add(app, GMAIL)
    app.google.mailbox = "wrong@gmail.example"
    response = await app.connect(f"{API}/mailboxes/{mailbox['id']}/sign-in")
    assert response.status_code == 403
    assert "wrong@gmail.example" in response.text
    assert app.google.revoked == ["refresh-secret"]
    assert await app.all(OAuthToken) == []
    assert (await app.one(ConnectedAccount)).status == "NEEDS_REAUTH"


async def test_secrets_are_encrypted_and_deleted(app: App) -> None:
    mailbox = await add(app, GMAIL)
    account = await app.one(ConnectedAccount)
    assert account.secret_enc and b"own-secret" not in account.secret_enc
    answer = await app.browser.get(f"{API}/integrations")
    assert "own-client" in answer.text and "own-secret" not in answer.text
    assert (await app.browser.delete(f"{API}/mailboxes/{mailbox['id']}")).status_code == 200
    assert (await app.one(ConnectedAccount)).secret_enc is None
    path = f"{API}/mailboxes/{mailbox['id']}/sign-in"
    assert (await app.browser.get(path)).status_code == 404


async def test_the_mailbox_in_the_settings_is_not_added_twice(app: App) -> None:
    assert "Connect Gmail" in (await add(app, GMAIL | {"address": MAILBOX}, 409))["detail"]


# Outlook


async def test_outlook_mail_is_read(app: App) -> None:
    ms = app.google.microsoft
    ms.messages = [outlook("one"), outlook("two"), outlook("three"), outlook("d", isDraft=True)]
    earlier = (datetime.now(UTC) - timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
    ms.messages[1]["receivedDateTime"] = earlier
    ms.sent = [outlook("answer", conversationId="two")]
    assert "Outlook is connected" in (await connect_outlook(app)).text
    await app.sync(*[NORMAL | {"requires_reply": True}] * 3)
    items = {item["subject"]: item for item in await app.emails()}
    assert set(items) == {"one", "two", "three"}
    assert items["one"]["sender"] == {"name": "Asha", "address": "asha@work.example"}
    assert [name for name, item in items.items() if item["analysis"]["replied"]] == ["two"]
    detail = await app.browser.get(f"{API}/gmail/emails/{items['one']['id']}")
    assert detail.json()["body_text"] == "Visible"

    ms.messages.append(outlook("four"))
    app.google.requests.clear()
    await app.sync()
    read = [r.url.path.rsplit("/", 1)[1] for r in app.google.requests]
    assert read == ["delta", "delta", "four"]
    # A bookmark that is too old starts over, without storing anything twice
    ms.expired = True
    await app.sync()
    assert len(await app.all(Email)) == 5


async def test_the_microsoft_token_goes_only_to_microsoft(app: App) -> None:
    ms = app.google.microsoft
    ms.messages, ms.next_host = [outlook("one")], "https://microsoft.evil.example"
    await connect_outlook(app)
    await app.sync()
    assert (await app.one(Job)).last_error == "mail_service_refused"
    assert "microsoft.evil.example" not in {r.url.host for r in app.google.requests}


async def test_a_wrong_microsoft_account_and_a_wrong_callback_are_refused(app: App) -> None:
    app.google.microsoft.account = "wrong@outlook.example"
    assert (await connect_outlook(app)).status_code == 403
    location = (await app.browser.get(f"{API}/gmail/auth")).headers["location"]
    state = parse_qs(urlsplit(location).query)["state"][0]
    params = {"state": state, "code": "x"}
    response = await app.browser.get(f"{API}/outlook/callback", params=params)
    assert response.status_code == 409
    assert await app.all(OAuthToken) == []


# IMAP


async def test_imap_mail_is_read_without_changing_it(app: App) -> None:
    app.imap.folders["INBOX"] = [raw("one", text="Please answer"), raw("two")]
    app.imap.folders['"Sent Items"'] = [raw("re", answers="one", sender="me@company.example")]
    mailbox = await add(app, IMAP)
    assert (mailbox["status"], mailbox["username"]) == ("ACTIVE", "me@company.example")
    await app.sync(*[NORMAL | {"requires_reply": True}] * 2)
    items = {item["subject"]: item for item in await app.emails()}
    assert items["one"]["snippet"] == "Please answer"
    assert set(items) == {"one", "two"}
    # The fake server's clock gives the answer the second of its place in the folder
    await app.sql("UPDATE emails SET received_at = now() WHERE direction = 'OUTGOING'")
    items = {item["subject"]: item for item in await app.emails()}
    assert [name for name, item in items.items() if item["analysis"]["replied"]] == ["one"]

    app.imap.folders["INBOX"].append(raw("three"))
    app.imap.commands.clear()
    await app.sync()
    fetched = [c for c in app.imap.commands if "BODY.PEEK[]" in c]
    assert len(fetched) == 1 and fetched[0].startswith("FETCH 3 ")
    assert app.imap.commands[-1] == "LOGOUT"
    await app.sync()
    assert len(await app.all(Email)) == 4


async def test_a_wrong_password_and_server_are_explained(app: App) -> None:
    refused = await add(app, IMAP | {"password": "wrong"}, 409)
    assert "app password" in refused["detail"]
    app.imap.failure = ssl.SSLCertVerificationError("bad name")
    assert "certificate" in (await add(app, IMAP, 409))["detail"]
    app.imap.failure = TimeoutError()
    assert "No answer from mail.company.example" in (await add(app, IMAP, 409))["detail"]
    assert await app.all(ConnectedAccount) == []


async def test_a_changed_password_is_asked_for_again(app: App) -> None:
    await add(app, IMAP)
    await app.sync()
    app.imap.password = "new one"
    await app.sync()
    assert (await app.one(ConnectedAccount)).status == "NEEDS_REAUTH"
    assert [log.action for log in await app.all(AuditLog)] == [
        "mailbox.added",
        "mailbox.permission_lost",
    ]
    await add(app, IMAP | {"password": "new one"})
    assert (await app.one(ConnectedAccount)).status == "ACTIVE"


@pytest.mark.parametrize(
    "change",
    [
        {"host": "imap.gmail.com"},
        {"host": "outlook.office365.com"},
        {"host": "https://mail.example.com"},
        {"password": "a\r\nb"},
        {"username": "a\r\nb"},
        {"address": "nobody"},
        {"port": 0},
        {"extra": 1},
    ],
)
async def test_unsuitable_details_are_refused(app: App, change: dict[str, Any]) -> None:
    assert "a\r\nb" not in str(await add(app, IMAP | change, 422))
    assert app.imap.commands == []


# All of them together


async def test_each_mailbox_has_its_own_figures(app: App) -> None:
    await app.connect()
    app.google.deliver(gmail_message("a"))
    app.imap.folders["INBOX"] = [raw("down"), raw("news")]
    mailbox = await add(app, IMAP)
    await app.sync(*[NORMAL | {"priority": "URGENT"}] * 3)
    everything = await overview(app)
    assert everything["counts"]["total"] == 3
    totals = {item["address"]: item["counts"]["urgent"] for item in everything["mailboxes"]}
    assert totals == {MAILBOX: 1, "me@company.example": 2}
    one = await overview(app, mailbox=mailbox["id"])
    assert one["counts"]["total"] == 2 and len(one["mailboxes"]) == 2
    assert {item["mailbox"] for item in one["attention"]} == {"me@company.example"}
    # Gmail sorts its own mail only
    assert everything["categories"] == [{"category": "PRIMARY", "count": 1}]
    assert [sum(d["count"] for d in body["days"]) for body in (everything, one)] == [3, 2]


async def test_one_broken_mailbox_does_not_stop_the_others(app: App) -> None:
    await app.connect()
    await add(app, IMAP)
    app.imap.failure = TimeoutError()
    app.google.deliver(gmail_message("a"))
    await app.sync()
    assert len(await app.emails()) == 1
    found = (await app.browser.get(f"{API}/integrations")).json()["mailboxes"]
    assert {item["address"]: item["last_error"] for item in found} == {
        MAILBOX: None,
        "me@company.example": "mail_service_unavailable",
    }


async def test_the_briefing_sums_up_each_mailbox(app: App) -> None:
    await app.connect()
    app.google.deliver(gmail_message("a", subject="Lease"))
    app.imap.folders["INBOX"] = [raw("Invoice")]
    await add(app, IMAP)
    await app.sync()
    wording = {
        "overview": "A calm day.",
        "top": [],
        "mailboxes": [{"number": 2, "summary": "One invoice came in."}],
    }
    await app.browser.post(f"{API}/briefings/generate")
    llm = ScriptedLLM(wording)
    async with app.worker(llm) as worker:
        while await worker.run_one():
            pass
    assert "me@company.example" in llm.prompts[0].content
    body = (await app.browser.get(f"{API}/briefings/latest")).json()["content"]
    assert [(m["address"], m["email"]["total"], m["wording"]) for m in body["mailboxes"]] == [
        (MAILBOX, 1, None),
        ("me@company.example", 1, "One invoice came in."),
    ]
    assert [m["subject"] for m in body["mailboxes"][1]["mail"]] == ["Invoice"]
    assert len(await app.all(Briefing)) == 1
    assert (await app.all(Job))[-1].kind == BRIEFING_JOB
