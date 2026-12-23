"""Emails the daily briefing to the owner's own Gmail, once they turned that on.

One email a day at most. What failed before it left is tried again. What may have left is not,
because a missing briefing is better than several copies.
"""

import re
import uuid
from collections.abc import Sequence
from datetime import date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import JobError, PermanentJobError
from app.database.session import Database
from app.integrations.gmail.sender import SendUncertainError
from app.integrations.mail import MailUnauthorizedError
from app.models import Briefing, DeliveryStatus, NotificationLog, User
from app.repositories.briefings import BriefingRepository
from app.repositories.jobs import JobRepository
from app.repositories.notifications import NotificationRepository
from app.repositories.users import UserRepository
from app.services.audit import Actor, record_audit
from app.services.briefings import BriefingService
from app.services.jobs import enqueue
from app.services.mailboxes import DELIVERY_JOB, Mailboxes

ATTEMPTS = 8
# Mail with this subject from the owner's own address is not read again as news
SUBJECT = "Jarvis briefing"
# A model that takes longer than this does not hold up the email
WAIT_FOR_WORDING = timedelta(hours=1)
HISTORY = 14


class BriefingTooOldError(PermanentJobError):
    code = "briefing_too_old"


class DeliveryService:
    """The owner's side."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def latest(self, user_id: uuid.UUID) -> Sequence[NotificationLog]:
        return await NotificationRepository(self._session).latest(user_id, HISTORY)


class BriefingDelivery:
    """The worker's side."""

    def __init__(self, database: Database, mailboxes: Mailboxes) -> None:
        self._database = database
        self._mailboxes = mailboxes

    async def queue_due(self) -> bool:
        """After today's briefing is written, or has waited long enough for the model."""
        async with self._database.session() as session:
            owner = await UserRepository(session).first()
            if owner is None or not (owner.briefing_enabled and owner.briefing_email):
                return False
            now = datetime.now(ZoneInfo(owner.timezone))
            key = f"{owner.id}:{now.date()}"
            if now.time() < owner.briefing_time or await JobRepository(session).exists(
                DELIVERY_JOB, key
            ):
                return False
            briefing = await BriefingRepository(session).get(owner.id, now.date())
            if briefing is None:
                return False
            if briefing.created_at > now - WAIT_FOR_WORDING and await BriefingService(
                session
            ).being_written(briefing):
                return False
            await enqueue(
                session,
                user_id=owner.id,
                kind=DELIVERY_JOB,
                payload={"day": now.date().isoformat()},
                dedupe_key=key,
                max_attempts=ATTEMPTS,
                priority=5,
            )
            await session.commit()
            return True

    async def run(self, user_id: uuid.UUID, day: date) -> None:
        async with self._database.session() as session:
            owner = await session.get_one(User, user_id)
            earlier = await NotificationRepository(session).get(user_id, day)
            briefing = await BriefingRepository(session).get(user_id, day)
        if earlier is not None and earlier.status == DeliveryStatus.SENDING:
            # The program stopped in the middle, so it may have left
            await self._record(user_id, day, DeliveryStatus.UNCERTAIN, SendUncertainError.code)
            return
        if earlier is not None and earlier.status != DeliveryStatus.FAILED:
            return
        if not owner.briefing_email or briefing is None:
            return
        try:
            if day != datetime.now(ZoneInfo(owner.timezone)).date():
                raise BriefingTooOldError
            sender = await self._mailboxes.sender(user_id)
            await self._record(user_id, day, DeliveryStatus.SENDING)
            await sender.send_to_self(f"{SUBJECT}, {day:%A %d %B %Y}", compose(briefing, owner))
        except SendUncertainError as exc:
            await self._record(user_id, day, DeliveryStatus.UNCERTAIN, exc.code)
            raise
        except Exception as exc:
            code = exc.code if isinstance(exc, JobError) else type(exc).__name__
            await self._record(user_id, day, DeliveryStatus.FAILED, code)
            if isinstance(exc, MailUnauthorizedError):
                await self._mailboxes.renew_sending(user_id)
            raise
        await self._record(user_id, day, DeliveryStatus.SENT)

    async def _record(
        self, user_id: uuid.UUID, day: date, status: DeliveryStatus, error: str | None = None
    ) -> None:
        async with self._database.session() as session:
            await NotificationRepository(session).record(
                user_id, day, self._mailboxes.main_address, status, error
            )
            if status is DeliveryStatus.SENT:
                record_audit(
                    session,
                    user_id=user_id,
                    actor=Actor.SYSTEM,
                    action="briefing.emailed",
                    entity_type="user",
                    entity_id=user_id,
                    detail={"day": day.isoformat()},
                )
            await session.commit()


def compose(briefing: Briefing, owner: User) -> str:
    """The briefing as plain text. Subjects and names in it were written by other people."""
    content, zone = briefing.content, ZoneInfo(owner.timezone)
    parts = [briefing.wording] if briefing.wording else []
    if content["top"]:
        lines = [f"{n}. {_line(item['title'])}" for n, item in enumerate(content["top"], 1)]
        parts.append("\n".join(["FIRST OF ALL", *lines]))
    parts.append(_figures("EMAIL, LAST 24 HOURS", content["email"]))
    if content.get("mailboxes"):
        for mailbox in content["mailboxes"]:
            parts.append(_figures(mailbox["address"], mailbox["email"]))
            if mailbox.get("wording"):
                parts.append(mailbox["wording"])
            parts += [_mail(item) for item in mailbox["mail"]]
    else:
        parts += [_mail(item) for item in content["attention"]]
    tasks = [_task(item, zone) for item in content["tasks"]]
    parts.append("\n".join([f"TASKS, {content['open_tasks']} OPEN", *tasks]))
    parts.append(
        "Written by Jarvis. The AI can be wrong, so open the original before you act on something "
        "important. To stop this email, open Settings in Jarvis."
    )
    return "\n\n".join(parts) + "\n"


def _line(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip() or "(no subject)"


def _figures(title: str, email: dict[str, int]) -> str:
    lines = [
        title,
        f"{email['total']} new, {email['urgent']} urgent, {email['important']} important, "
        f"{email['needs_reply']} to answer.",
    ]
    if email["not_read"]:
        lines.append(f"The AI has not read {email['not_read']} of them yet.")
    return "\n".join(lines)


def _mail(item: dict[str, Any]) -> str:
    mark = f" [{item['priority'].lower()}]" if item["priority"] in {"URGENT", "IMPORTANT"} else ""
    return f"- {_line(item['subject'])}{mark}\n  {_line(item['sender'])}: {_line(item['summary'])}"


def _task(item: dict[str, Any], zone: ZoneInfo) -> str:
    if not item["due_at"]:
        return f"- {_line(item['title'])}"
    due = datetime.fromisoformat(item["due_at"]).astimezone(zone)
    return f"- {_line(item['title'])} (due {due:%a %d %b, %H:%M})"
