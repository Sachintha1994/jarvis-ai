"""The overview figures and the screens themselves."""

from datetime import UTC, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import httpx
import pytest

from app.core.config import LLMProvider
from app.integrations.llm.sample import SampleClient
from app.models import Email, EmailSummary, Job
from app.services.mail_sync import ANALYSIS_JOB
from tests.conftest import running_client
from tests.fakes import MAILBOX, gmail_message
from tests.integration.test_gmail import NORMAL, App, app

__all__ = ["app"]
pytestmark = pytest.mark.integration

COLOMBO = ZoneInfo("Asia/Colombo")


async def overview(app: App) -> dict[str, Any]:
    response = await app.browser.get("/api/v1/dashboard/overview")
    assert response.status_code == 200, response.text
    body: dict[str, Any] = response.json()
    return body


async def test_an_empty_overview(app: App) -> None:
    body = await overview(app)
    assert body["mailboxes"] == []
    assert set(body["counts"].values()) == {0}
    assert len(body["days"]) == 7
    assert body["attention"] == body["deadlines"] == body["senders"] == []


async def test_the_overview_needs_a_login(app: App) -> None:
    app.browser.headers.pop("cookie")
    assert (await app.browser.get("/api/v1/dashboard/overview")).status_code == 401


async def test_figures_and_lists(app: App) -> None:
    await app.connect()
    now = datetime.now(UTC)
    due = (datetime.now(COLOMBO) + timedelta(days=3)).date().isoformat()
    answers = {
        "old": NORMAL,
        "answered": NORMAL | {"priority": "IMPORTANT", "requires_reply": True},
        "report": NORMAL
        | {
            "priority": "IMPORTANT",
            "requires_reply": True,
            "deadline": due,
            "deadline_text": "by Friday",
        },
        "down": NORMAL | {"priority": "URGENT"},
        "prize": NORMAL | {"priority": "SPAM", "requires_reply": True},
    }
    # Each arrives alone, so that the scripted answer meets its own email
    for age, (name, answer) in zip((9 * 24, 30, 3, 2, 1), answers.items(), strict=True):
        app.google.deliver(
            gmail_message(
                name,
                body="Please send it by Friday.",
                labels=("INBOX", "CATEGORY_PROMOTIONS") if name == "prize" else ("INBOX",),
                sender="Shop <shop@x.example>" if name == "prize" else "Asha <asha@work.example>",
                received=now - timedelta(hours=age),
            )
        )
        await app.sync(answer)
    app.google.deliver(
        gmail_message("mine", sender=MAILBOX, to="asha@work.example", thread="answered",
                      labels=("SENT",))
    )  # fmt: skip
    await app.sync()

    body = await overview(app)
    [mailbox] = body["mailboxes"]
    assert (mailbox["address"], mailbox["status"]) == (MAILBOX, "ACTIVE")
    assert mailbox["counts"] == body["counts"]
    midnight = datetime.now(COLOMBO).replace(hour=0, minute=0, second=0, microsecond=0)
    today = sum(now - timedelta(hours=age) >= midnight for age in (3, 2, 1))
    assert body["counts"] == {
        "total": 4, "today": today, "urgent": 1, "important": 2, "needs_reply": 1,
        "analysed": 4, "waiting": 0, "failed": 0, "test_only": 0,
    }  # fmt: skip
    assert sum(day["count"] for day in body["days"]) == 4
    assert body["days"][-1] == {"day": midnight.date().isoformat(), "count": today}
    assert body["categories"] == [
        {"category": "PRIMARY", "count": 3},
        {"category": "PROMOTIONS", "count": 1},
    ]
    assert [(s["sender"]["address"], s["count"]) for s in body["senders"]] == [
        ("asha@work.example", 3),
        ("shop@x.example", 1),
    ]
    # Urgent first. Answered mail and spam are left out.
    assert [item["analysis"]["priority"] for item in body["attention"]] == ["URGENT", "IMPORTANT"]
    assert [item["analysis"]["deadline_text"] for item in body["deadlines"]] == ["by Friday"]


async def test_a_day_starts_at_the_owners_midnight(app: App) -> None:
    await app.connect()
    midnight = datetime.now(COLOMBO).replace(hour=0, minute=0, second=0, microsecond=0)
    app.google.deliver(
        gmail_message("before", received=midnight - timedelta(minutes=1)),
        gmail_message("after", received=midnight),
    )
    await app.sync()
    assert [day["count"] for day in (await overview(app))["days"]] == [0, 0, 0, 0, 0, 1, 1]


async def test_canned_summaries_are_hidden_and_read_again_by_a_real_model(app: App) -> None:
    await app.connect()
    now = datetime.now(UTC)
    app.google.deliver(
        gmail_message("older", subject="Older", body="today", received=now - timedelta(hours=2)),
        gmail_message("newer", subject="Newer", body="today", received=now - timedelta(hours=1)),
    )
    app.settings = app.settings.model_copy(update={"llm_provider": LLMProvider.SAMPLE})
    await app.browser.post("/api/v1/gmail/sync")
    async with app.worker(SampleClient()) as worker:
        while await worker.run_one():
            pass
        await worker.keep_house_once()  # Changes nothing while the sample client is chosen
    assert len(await app.all(EmailSummary)) == 2
    assert [item["analysis"] for item in await app.emails()] == [None, None]
    assert await app.emails(priority="URGENT") == []
    counts = (await overview(app))["counts"]
    assert (counts["test_only"], counts["analysed"], counts["urgent"]) == (2, 0, 0)

    app.settings = app.settings.model_copy(update={"llm_provider": LLMProvider.LOCAL})
    async with app.worker() as worker:
        await worker.keep_house_once()
    assert (await overview(app))["counts"]["waiting"] == 2
    waiting = [job for job in await app.all(Job) if job.kind == ANALYSIS_JOB]
    waiting.sort(key=lambda job: job.run_at)
    subjects = {str(email.id): email.subject for email in await app.all(Email)}
    assert [subjects[job.payload["email_id"]] for job in waiting] == ["Newer", "Older"]
    await app.sync()
    assert [item["analysis"]["summary"] for item in await app.emails()] == ["News", "News"]
    assert (await overview(app))["counts"]["test_only"] == 0


async def test_the_screens_are_served_with_a_strict_policy(app: App) -> None:
    app.browser.headers.pop("cookie")
    page = await app.browser.get("/")
    assert page.status_code == 200
    assert '<div id="root">' in page.text
    policy = page.headers["content-security-policy"]
    assert "script-src 'self';" in policy
    assert "font-src 'self';" in policy
    assert "frame-ancestors 'none'" in policy
    assert "unsafe" not in policy
    assert page.headers["cache-control"] == "no-cache"
    script = page.text.split('src="')[1].split('"')[0]
    answer = await app.browser.get(script)
    assert answer.status_code == 200
    assert "immutable" in answer.headers["cache-control"]


@pytest.mark.parametrize(
    "path", ["/api/v1/nothing", "/assets/missing.js", "/assets/%2e%2e/%2e%2e/main.py", "/.env"]
)
async def test_unknown_paths_and_other_files_are_not_found(
    client: httpx.AsyncClient, path: str
) -> None:
    response = await client.get(path)
    assert response.status_code == 404
    assert response.json()["code"] == "not_found"


async def test_the_api_still_answers_beside_the_screens(app: App) -> None:
    async with running_client(app.browser._transport.app) as browser:  # type: ignore[attr-defined]
        assert (await browser.get("/api/v1/health/live")).json() == {"status": "ok"}
        assert (await browser.post("/api/v1/dashboard/overview")).status_code == 405
