"""Notifications on the owner's computer: new urgent mail, and deadlines that come close.

The worker notes what to show. An open Jarvis window asks for it and shows it, so nothing
goes through a notification service of another company.
"""

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, time, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy.ext.asyncio import AsyncSession

from app.database.session import Database
from app.models import OPEN_TASKS, Alert, AlertKind, Priority, Task
from app.repositories.alerts import AlertRepository
from app.repositories.emails import EmailRepository, EmailRow
from app.repositories.tasks import TaskRepository
from app.repositories.users import UserRepository

# Older mail is no news. The model can also be hours behind.
FRESH = timedelta(days=1)
# How long before a clock time to say it
AHEAD = timedelta(hours=2)
MORNING, EVENING = time(9), time(18)
# A day without a clock time ends then
END_OF_DAY = time(23, 59)


def alert_from(due_at: datetime, zone: ZoneInfo) -> datetime:
    """When to say that a deadline is near: two hours before, or at 9:00 when it is just a
    day. What is due before 11:00 is said at 18:00 the evening before."""
    due = due_at.astimezone(zone)
    morning = datetime.combine(due.date(), MORNING, zone)
    if (due.hour, due.minute) == (END_OF_DAY.hour, END_OF_DAY.minute):
        return morning
    if due - AHEAD >= morning:
        return due - AHEAD
    return datetime.combine(due.date() - timedelta(days=1), EVENING, zone)


class AlertWatch:
    """The worker's side."""

    def __init__(self, database: Database) -> None:
        self._database = database

    async def collect(self) -> int:
        """Safe to repeat. Each thing is noted once, and a moved deadline once more."""
        async with self._database.session() as session:
            owner = await UserRepository(session).first()
            if owner is None:
                return 0
            now, zone = datetime.now(UTC), ZoneInfo(owner.timezone)
            emails, alerts = EmailRepository(session), AlertRepository(session)
            added = 0
            for row in await emails.newly_urgent(owner.id, now - FRESH):
                added += await alerts.add_once(
                    user_id=owner.id,
                    kind=AlertKind.URGENT,
                    email_id=row.email.id,
                    dedupe_key=f"urgent:{row.email.id}",
                )
            # Nothing is said more than a day and a half before
            until = now + timedelta(days=2)
            for task in await TaskRepository(session).due_between(owner.id, now, until):
                if task.due_at is not None and alert_from(task.due_at, zone) <= now:
                    # An email can make several tasks with the same deadline
                    subject = task.source_email_id or task.id
                    added += await alerts.add_once(
                        user_id=owner.id,
                        kind=AlertKind.DEADLINE,
                        task_id=task.id,
                        due_at=task.due_at,
                        dedupe_key=f"deadline:{subject}:{task.due_at.timestamp():.0f}",
                    )
            for row in await emails.due_without_task(owner.id, now, until):
                due_at = row.summary.deadline if row.summary else None
                if due_at is not None and alert_from(due_at, zone) <= now:
                    added += await alerts.add_once(
                        user_id=owner.id,
                        kind=AlertKind.DEADLINE,
                        email_id=row.email.id,
                        due_at=due_at,
                        dedupe_key=f"deadline:{row.email.id}:{due_at.timestamp():.0f}",
                    )
            await session.commit()
            return added


@dataclass(frozen=True)
class DueAlert:
    alert: Alert
    email: EmailRow | None
    task: Task | None


class AlertService:
    """The owner's side."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def take(self, user_id: uuid.UUID) -> list[DueAlert]:
        """What to show now. Each is given out once, and only if it still matters: the window
        may have been closed for days."""
        now = datetime.now(UTC)
        due = []
        for alert in await AlertRepository(self._session).take(user_id):
            found = await self._subject(alert, user_id)
            if alert.created_at > now - FRESH and _matters(found, now):
                due.append(found)
        await self._session.commit()
        return due

    async def _subject(self, alert: Alert, user_id: uuid.UUID) -> DueAlert:
        email = task = None
        if alert.email_id is not None:
            email = await EmailRepository(self._session).get(alert.email_id, user_id)
        if alert.task_id is not None:
            task = await TaskRepository(self._session).get(alert.task_id, user_id)
        return DueAlert(alert, email, task)


def _matters(found: DueAlert, now: datetime) -> bool:
    alert, email, task = found.alert, found.email, found.task
    if alert.due_at is not None and alert.due_at < now:
        return False
    if task is not None:
        return task.status in OPEN_TASKS and task.due_at == alert.due_at
    if email is None or email.replied:
        return False
    if alert.kind == AlertKind.URGENT:
        return email.priority == Priority.URGENT
    return email.priority != Priority.SPAM
