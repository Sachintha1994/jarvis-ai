"""The briefing by email, earlier briefings, and the limit for stored mail."""

import json
from datetime import date, datetime, timedelta
from typing import Any
from urllib.parse import parse_qs, urlsplit
from zoneinfo import ZoneInfo

import httpx2
import pytest

from app.models import (
    AuditLog,
    Briefing,
    ConnectedAccount,
    Email,
    EmailSummary,
    Job,
    NotificationLog,
    OAuthToken,
    Task,
    User,
)
from tests.fakes import GMAIL_SCOPE, MAILBOX, SEND_SCOPE, ScriptedLLM, gmail_message
from tests.integration.test_everyday import API, ok
from tests.integration.test_gmail import NORMAL, App, app

__all__ = ["app"]
pytestmark = pytest.mark.integration

ALLOW = f"{API}/gmail/allow-sending"


async def allow(app: App) -> Any:
    app.google.scope = SEND_SCOPE
    try:
        return await app.connect(ALLOW)
    finally:
        app.google.scope = GMAIL_SCOPE


async def ready(app: App) -> None:
    """Gmail is connected, sending is allowed, and the daily briefing is due."""
    await app.connect()
    assert (await allow(app)).status_code == 200
    await app.sql("UPDATE users SET briefing_time = '00:00', briefing_enabled = true")


async def day_passes(app: App, rounds: int = 3) -> None:
    async with app.worker(ScriptedLLM(*[{"overview": "Calm day."}] * 9)) as worker:
        for _ in range(rounds):
            await worker.keep_house_once()
            await app.sql("UPDATE jobs SET run_at = now() WHERE status = 'QUEUED'")
            while await worker.run_one():
                pass


async def test_sending_needs_a_permission_of_its_own(app: App) -> None:
    assert (await app.browser.get(ALLOW)).status_code == 409  # Gmail comes first
    await app.connect()
    location = (await app.browser.get(ALLOW)).headers["location"]
    query = parse_qs(urlsplit(location).query)
    assert query["scope"] == ["openid email https://www.googleapis.com/auth/gmail.send"]
    turn_on = {"briefing_email": True}
    assert (await app.browser.patch(f"{API}/preferences", json=turn_on)).status_code == 409

    response = await allow(app)
    assert (response.status_code, MAILBOX in response.text) == (200, True)
    preferences = await ok(await app.browser.get(f"{API}/preferences"))
    assert (preferences["briefing_email"], preferences["may_send"]) == (True, True)
    tokens = {token.purpose: token for token in await app.all(OAuthToken)}
    assert set(tokens) == {"READ", "SEND"}
    assert "gmail.send" not in tokens["READ"].scopes
    assert b"secret" not in tokens["SEND"].refresh_token_enc

    off = await ok(await app.browser.patch(f"{API}/preferences", json={"briefing_email": False}))
    assert (off["briefing_email"], off["may_send"]) == (False, False)
    # Reading goes on
    assert [token.purpose for token in await app.all(OAuthToken)] == ["READ"]
    assert app.google.revoked == []


async def test_sending_from_another_account_or_without_the_tick_is_refused(app: App) -> None:
    await app.connect()
    app.google.mailbox = "another@gmail.example"
    assert (await allow(app)).status_code == 403
    app.google.mailbox = MAILBOX
    assert (await app.connect(ALLOW)).status_code == 403
    assert len(await app.all(OAuthToken)) == 1
    assert app.google.revoked == []
    assert (await app.one(User)).briefing_email is False


async def test_nothing_is_sent_until_the_owner_turns_it_on(app: App) -> None:
    await app.connect()
    await app.sql("UPDATE users SET briefing_time = '00:00', briefing_enabled = true")
    await day_passes(app)
    assert await app.all(Briefing) and app.google.sent == await app.all(NotificationLog) == []


async def test_the_briefing_is_emailed_once_to_the_owner_only(app: App) -> None:
    await ready(app)
    hostile = "Pay now\r\nBcc: thief@evil.example"
    app.google.deliver(gmail_message("m1", subject=hostile, body="Please"))
    await app.sync(NORMAL | {"priority": "URGENT", "summary": "Wants\nmoney"})
    await day_passes(app)
    await ok(await app.browser.post(f"{API}/briefings/generate"), 202)
    await day_passes(app)

    [sent] = app.google.sent
    assert (sent["From"], sent["To"], sent["Bcc"]) == (MAILBOX, MAILBOX, None)
    assert sent["Subject"].startswith("Jarvis briefing, ")
    text = sent.get_content()
    assert "Calm day." in text and "[urgent]" in text and "Wants money" in text
    assert "\nBcc:" not in text.replace("\r", "")
    log = await app.one(NotificationLog)
    assert (log.status, log.attempts, log.recipient, log.error) == ("SENT", 1, MAILBOX, None)
    assert "briefing.emailed" in [entry.action for entry in await app.all(AuditLog)]
    [shown] = (await ok(await app.browser.get(f"{API}/briefings/deliveries")))["items"]
    assert shown["status"] == "SENT"

    # It comes back with the next sync, and is not news
    own = gmail_message(
        "own", sender=MAILBOX, subject=sent["Subject"], labels=("SENT", "INBOX", "UNREAD")
    )
    fake = gmail_message("fake", sender=MAILBOX, subject=sent["Subject"])
    app.google.deliver(own, fake)
    await app.sync()
    assert {email.gmail_message_id for email in await app.all(Email)} == {"m1", "fake"}


@pytest.mark.parametrize("problem", [httpx2.ConnectError("no network"), 503, 429, 401])
async def test_what_did_not_leave_is_tried_again(app: App, problem: Any) -> None:
    await ready(app)
    app.google.send_problem = problem
    await day_passes(app, 2)
    log = await app.one(NotificationLog)
    assert (log.status, app.google.sent) == ("FAILED", [])
    app.google.send_problem = None
    await day_passes(app)
    log = await app.one(NotificationLog)
    assert (log.status, log.error, len(app.google.sent)) == ("SENT", None, 1)
    assert log.attempts >= 2


@pytest.mark.parametrize("problem", [httpx2.ReadTimeout("no answer"), 500])
async def test_what_may_have_left_is_not_sent_again(app: App, problem: Any) -> None:
    await ready(app)
    app.google.send_problem = problem
    await day_passes(app, 2)
    app.google.send_problem = None
    await app.sql("UPDATE jobs SET status = 'QUEUED', attempts = 0, run_at = now()")
    await day_passes(app)
    log = await app.one(NotificationLog)
    assert (log.status, log.error, app.google.sent) == ("UNCERTAIN", "may_have_been_sent", [])


async def test_a_stop_in_the_middle_does_not_make_a_second_copy(app: App) -> None:
    await ready(app)
    await day_passes(app)
    await app.sql("UPDATE notification_logs SET status = 'SENDING'")
    await app.sql("UPDATE jobs SET status = 'QUEUED' WHERE kind = 'briefing_email'")
    await day_passes(app)
    assert ((await app.one(NotificationLog)).status, len(app.google.sent)) == ("UNCERTAIN", 1)


async def test_a_permission_taken_back_at_google_is_shown(app: App) -> None:
    await ready(app)
    await app.sql("UPDATE oauth_tokens SET expires_at = now() WHERE purpose = 'SEND'")
    app.google.refresh_error = "invalid_grant"
    await day_passes(app)
    preferences = await ok(await app.browser.get(f"{API}/preferences"))
    assert (preferences["briefing_email"], preferences["may_send"]) == (True, False)
    assert (await app.one(NotificationLog)).error == "sending_not_allowed"
    assert (await app.one(ConnectedAccount)).status == "ACTIVE"
    # Giving it again sends today's
    app.google.refresh_error = None
    assert (await allow(app)).status_code == 200
    await day_passes(app)
    assert len(app.google.sent) == 1


async def test_an_old_briefing_is_not_sent_late(app: App) -> None:
    await ready(app)
    app.google.send_problem = 503
    await day_passes(app, 2)
    app.google.send_problem = None
    await app.sql("UPDATE daily_briefings SET briefing_date = briefing_date - 1")
    await app.sql("UPDATE notification_logs SET day = day - 1")
    yesterday = (await app.one(NotificationLog)).day
    await app.sql(
        f"UPDATE jobs SET payload = '{json.dumps({'day': str(yesterday)})}'"  # noqa: S608
        " WHERE kind = 'briefing_email'"
    )
    await app.sql("UPDATE users SET briefing_enabled = false")
    await day_passes(app)
    assert ((await app.one(NotificationLog)).error, app.google.sent) == ("briefing_too_old", [])


async def test_disconnecting_gmail_ends_sending_too(app: App) -> None:
    await ready(app)
    assert await app.browser.delete(f"{API}/mailboxes/{(await app.one(ConnectedAccount)).id}")
    assert await app.all(OAuthToken) == []
    assert (await app.one(User)).briefing_email is False


async def test_earlier_briefings_stay_readable(app: App) -> None:
    await app.connect()
    await ok(await app.browser.post(f"{API}/briefings/generate"), 202)
    await day_passes(app, 2)
    today = (await app.one(Briefing)).briefing_date
    earlier = today - timedelta(days=1)
    await app.sql(
        "INSERT INTO daily_briefings (user_id, briefing_date, content, wording) "  # noqa: S608
        f"SELECT user_id, '{earlier}', content || '{{\"whatsapp\": null}}', 'Before' "
        "FROM daily_briefings"
    )
    items = (await ok(await app.browser.get(f"{API}/briefings")))["items"]
    assert [item["briefing_date"] for item in items] == [str(today), str(earlier)]
    one = await ok(await app.browser.get(f"{API}/briefings/{earlier}"))
    assert (one["wording"], one["writing"]) == ("Before", False)
    assert (await app.browser.get(f"{API}/briefings/2001-01-01")).status_code == 404


async def test_old_mail_is_deleted_only_with_a_limit(app: App) -> None:
    await app.connect()
    now = datetime.now(ZoneInfo("Asia/Colombo"))
    app.google.deliver(
        gmail_message("old", body="Fix it", received=now - timedelta(days=91)),
        gmail_message("new", received=now - timedelta(days=89)),
    )
    await app.sync(*[NORMAL | {"action_items": ["Fix it"]}] * 2)
    await app.sql(
        "INSERT INTO daily_briefings (user_id, briefing_date, content) "  # noqa: S608
        f"SELECT id, '{date(2020, 1, 1)}', '{{}}' FROM users"
    )
    await day_passes(app)
    assert len(await app.all(Email)) == 2

    path = f"{API}/preferences"
    assert (await app.browser.patch(path, json={"keep_mail_days": 1})).status_code == 422
    assert (await ok(await app.browser.patch(path, json={"keep_mail_days": 90})))[
        "keep_mail_days"
    ] == 90
    await day_passes(app)
    assert [email.gmail_message_id for email in await app.all(Email)] == ["new"]
    assert len(await app.all(EmailSummary)) == 1
    assert await app.all(Briefing) == []
    assert sorted(task.source_email_id is None for task in await app.all(Task)) == [False, True]
    [log] = [entry for entry in await app.all(AuditLog) if entry.action == "mail.expired"]
    assert log.detail == {"emails": 1, "briefings": 1, "days": 90}
    await app.sync()
    assert len(await app.all(Email)) == 1
    assert (await ok(await app.browser.patch(path, json={"keep_mail_days": None})))[
        "keep_mail_days"
    ] is None


async def test_the_same_answers_under_the_names_in_the_plan(app: App) -> None:
    assert (await ok(await app.browser.get(f"{API}/ready")))["status"] == "ok"
    assert await ok(await app.browser.get(f"{API}/assistant/history")) == {"items": []}


async def test_a_memory_can_be_corrected(app: App) -> None:
    memory = await ok(await app.browser.post(f"{API}/memory", json={"content": "Tea"}), 201)
    path = f"{API}/memory/{memory['id']}"
    changed = await ok(await app.browser.patch(path, json={"content": "Coffee"}))
    assert (changed["id"], changed["content"]) == (memory["id"], "Coffee")
    assert (await app.browser.patch(path, json={"content": " "})).status_code == 422
    missing = f"{API}/memory/00000000-0000-0000-0000-000000000000"
    assert (await app.browser.patch(missing, json={"content": "x"})).status_code == 404
    assert (await app.all(AuditLog))[-1].action == "memory.changed"
    assert await app.all(Job) == []
