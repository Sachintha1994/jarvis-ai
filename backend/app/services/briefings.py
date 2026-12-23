"""The daily briefing. Figures and lists come from the database, so it is complete even
when the model is away. The model only adds wording and picks the top three.

It is shown in Jarvis. Emailing it to the owner is in `delivery.py`.
"""

import uuid
from collections.abc import Sequence
from datetime import UTC, date, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import NotFoundError, PermanentJobError
from app.database.session import Database
from app.models import SAMPLE_MODEL, Briefing, User
from app.repositories.accounts import AccountRepository
from app.repositories.briefings import BriefingRepository
from app.repositories.emails import EmailCounts, EmailFilter, EmailRepository, EmailRow
from app.repositories.jobs import JobRepository
from app.repositories.tasks import TaskRepository
from app.repositories.users import UserRepository
from app.services.jobs import enqueue

BRIEFING_JOB = "daily_briefing"
NEW_MAIL = timedelta(days=1)
STILL_OPEN = timedelta(days=7)
MAIL, TASKS, TOP = 6, 8, 3
MAIL_PER_MAILBOX = 4
HISTORY = 60


class BriefingMissingError(PermanentJobError):
    code = "briefing_missing"


class BriefingService:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session
        self._briefings = BriefingRepository(session)

    async def latest(self, user_id: uuid.UUID) -> Briefing:
        briefing = await self._briefings.latest(user_id)
        if briefing is None:
            raise NotFoundError("There is no briefing yet")
        return briefing

    async def earlier(self, user_id: uuid.UUID) -> Sequence[Briefing]:
        return await self._briefings.list(user_id, HISTORY)

    async def of(self, user_id: uuid.UUID, day: date) -> Briefing:
        briefing = await self._briefings.get(user_id, day)
        if briefing is None:
            raise NotFoundError("There is no briefing for this day")
        return briefing

    async def being_written(self, briefing: Briefing) -> bool:
        owner = await self._session.get_one(User, briefing.user_id)
        payload = _payload(owner, briefing.briefing_date)
        return await JobRepository(self._session).find_active(BRIEFING_JOB, payload) is not None

    async def request(self, user_id: uuid.UUID) -> uuid.UUID:
        """Write today's briefing again, or return the job that is doing so."""
        owner = await self._session.get_one(User, user_id, with_for_update=True)
        payload = _payload(owner, datetime.now(ZoneInfo(owner.timezone)).date())
        job_id = await JobRepository(self._session).find_active(BRIEFING_JOB, payload)
        if job_id is None:
            job_id = await enqueue(
                self._session, user_id=user_id, kind=BRIEFING_JOB, payload=payload, priority=5
            )
        await self._session.commit()
        return job_id


def _payload(owner: User, day: date) -> dict[str, Any]:
    return {"user_id": str(owner.id), "day": day.isoformat()}


class BriefingWriter:
    """The worker's side."""

    def __init__(self, database: Database) -> None:
        self._database = database

    async def queue_due(self) -> bool:
        """From the chosen time on, once a day. A computer that was off catches up later."""
        async with self._database.session() as session:
            owner = await UserRepository(session).first()
            if owner is None or not owner.briefing_enabled:
                return False
            now = datetime.now(ZoneInfo(owner.timezone))
            if now.time() < owner.briefing_time:
                return False
            if await BriefingRepository(session).get(owner.id, now.date()) is not None:
                return False
            key = f"{owner.id}:{now.date()}"
            if await JobRepository(session).exists(BRIEFING_JOB, key):
                return False
            await enqueue(
                session,
                user_id=owner.id,
                kind=BRIEFING_JOB,
                payload=_payload(owner, now.date()),
                dedupe_key=key,
                priority=5,
            )
            await session.commit()
            return True

    async def collect(self, user_id: uuid.UUID, day: date) -> None:
        """Save the briefing without the model's wording."""
        async with self._database.session() as session:
            owner = await session.get_one(User, user_id)
            zone = ZoneInfo(owner.timezone)
            now = datetime.now(UTC)
            end_of_day = datetime.combine(day + timedelta(days=1), time(), zone)
            emails, tasks = EmailRepository(session), TaskRepository(session)
            counts = await emails.counts(user_id, now - NEW_MAIL, now)
            waiting = await emails.needing_attention(user_id, None, now - STILL_OPEN, MAIL)
            open_tasks = await tasks.open(user_id, TASKS)
            mail = [_mail(row) for row in waiting]
            todo = [
                {
                    "id": str(task.id),
                    "title": task.title,
                    "priority": task.priority,
                    "due_at": task.due_at and task.due_at.isoformat(),
                    "source_email_id": task.source_email_id and str(task.source_email_id),
                    "due_today": task.due_at is not None and task.due_at < end_of_day,
                }
                for task in open_tasks
            ]
            content = {
                "email": _figures(counts),
                "mailboxes": await self._mailboxes(session, user_id, now),
                "open_tasks": await tasks.count_open(user_id),
                "attention": mail,
                "tasks": todo,
            }
            content["top"] = candidates(content)[:TOP]
            await BriefingRepository(session).save(user_id, day, content)
            await session.commit()

    @staticmethod
    async def _mailboxes(
        session: AsyncSession, user_id: uuid.UUID, now: datetime
    ) -> list[dict[str, Any]]:
        """Each mailbox by itself. With a single one that would only repeat the whole."""
        accounts = await AccountRepository(session).connected(user_id)
        if len(accounts) < 2:
            return []
        emails = EmailRepository(session)
        found = []
        for account in accounts:
            counts = await emails.counts(user_id, now - NEW_MAIL, now, account.id)
            waiting = await emails.needing_attention(
                user_id, account.id, now - STILL_OPEN, MAIL_PER_MAILBOX
            )
            latest = await emails.page(
                user_id,
                EmailFilter(received_from=now - NEW_MAIL, mailbox=account.id),
                None,
                MAIL_PER_MAILBOX,
            )
            shown = {row.email.id: row for row in [*waiting, *latest]}
            found.append(
                {
                    "id": str(account.id),
                    "address": account.external_account_id,
                    "email": _figures(counts),
                    "mail": [_mail(row) for row in list(shown.values())[:MAIL_PER_MAILBOX]],
                    "wording": None,
                }
            )
        return found

    async def load(self, user_id: uuid.UUID, day: date) -> tuple[dict[str, Any], datetime]:
        async with self._database.session() as session:
            owner = await session.get_one(User, user_id)
            briefing = await self._get(session, user_id, day)
            return briefing.content, datetime.now(ZoneInfo(owner.timezone))

    async def add_wording(
        self,
        user_id: uuid.UUID,
        day: date,
        overview: str,
        top: list[int],
        mailboxes: dict[int, str],
        model: str,
    ) -> None:
        """`top` and `mailboxes` use the numbers that the model was shown, from 1."""
        if model == SAMPLE_MODEL:
            return
        async with self._database.session() as session:
            briefing = await self._get(session, user_id, day)
            choices = candidates(briefing.content)
            chosen = [choices[n - 1] for n in dict.fromkeys(top) if 1 <= n <= len(choices)]
            # What the rules put first fills up what the model left out
            chosen += [item for item in briefing.content["top"] if item not in chosen]
            briefing.content = briefing.content | {
                "top": chosen[:TOP],
                "mailboxes": [
                    mailbox | {"wording": mailboxes.get(number)}
                    for number, mailbox in enumerate(briefing.content.get("mailboxes", []), 1)
                ],
            }
            briefing.wording, briefing.model = overview, model
            await session.commit()

    @staticmethod
    async def _get(session: AsyncSession, user_id: uuid.UUID, day: date) -> Briefing:
        briefing = await BriefingRepository(session).get(user_id, day)
        if briefing is None:
            raise BriefingMissingError
        return briefing


def _figures(counts: EmailCounts) -> dict[str, int]:
    return {
        "total": counts.total,
        "urgent": counts.urgent,
        "important": counts.important,
        "needs_reply": counts.needs_reply,
        "not_read": counts.waiting + counts.test_only,
    }


def _mail(row: EmailRow) -> dict[str, Any]:
    return {
        "id": str(row.email.id),
        "subject": row.email.subject,
        "sender": row.sender.display_name or row.sender.address,
        "summary": row.summary.summary if row.summary else row.email.snippet,
        "priority": row.summary.priority if row.summary else None,
    }


def candidates(content: dict[str, Any]) -> list[dict[str, str]]:
    """What could be a top priority, the most pressing first. A task that came from a listed
    mail is not named twice."""
    mail = content["attention"]
    listed = {item["id"] for item in mail}
    tasks = [task for task in content["tasks"] if task["source_email_id"] not in listed]
    urgent = [item for item in mail if item["priority"] == "URGENT"]
    ordered = [
        *(("EMAIL", item["id"], item["subject"]) for item in urgent),
        *(("TASK", item["id"], item["title"]) for item in tasks if item["due_today"]),
        *(("EMAIL", item["id"], item["subject"]) for item in mail if item not in urgent),
        *(("TASK", item["id"], item["title"]) for item in tasks if not item["due_today"]),
    ]
    return [{"type": kind, "id": item_id, "title": title} for kind, item_id, title in ordered]
