import uuid
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any

from sqlalchemy import (
    Select,
    String,
    and_,
    case,
    cast,
    delete,
    exists,
    func,
    literal,
    or_,
    select,
    tuple_,
    update,
)
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.models import (
    SAMPLE_MODEL,
    ConnectedAccount,
    Contact,
    Direction,
    Email,
    EmailAddress,
    EmailSummary,
    Priority,
    ProcessingStatus,
    Provider,
    Task,
)

# Canned summaries are never shown as if they were about the mail
REAL_SUMMARY = and_(EmailSummary.email_id == Email.id, EmailSummary.model != SAMPLE_MODEL)
# The owner's choice for the email comes first, then their rule for the sender, then the model
final_priority = func.coalesce(
    Email.owner_priority, EmailAddress.rule_priority, EmailSummary.priority
)
# Spam asks for nothing, also when only the owner calls it spam
ASKS_FOR_REPLY = and_(EmailSummary.requires_reply, final_priority != Priority.SPAM)
GMAIL_CATEGORIES = ("PROMOTIONS", "SOCIAL", "UPDATES", "FORUMS")


@dataclass(frozen=True)
class EmailRow:
    email: Email
    sender: EmailAddress
    summary: EmailSummary | None
    replied: bool
    # The address of the mailbox it is in
    mailbox: str

    @property
    def priority(self) -> Priority | None:
        """The owner's choice, or else their rule for the sender, or else the model's."""
        chosen = self.owners_priority or (self.summary.priority if self.summary else None)
        return Priority(chosen) if chosen else None

    @property
    def owners_priority(self) -> str | None:
        return self.email.owner_priority or self.sender.rule_priority

    @property
    def requires_reply(self) -> bool:
        return (
            self.summary is not None
            and self.summary.requires_reply
            and self.priority != Priority.SPAM
        )


@dataclass(frozen=True)
class EmailFilter:
    priority: Priority | None = None
    requires_reply: bool | None = None
    sender: str | None = None
    q: str | None = None
    received_from: datetime | None = None
    received_to: datetime | None = None
    only_analysed: bool = False
    mailbox: uuid.UUID | None = None


@dataclass(frozen=True)
class EmailCounts:
    total: int
    today: int
    urgent: int
    important: int
    needs_reply: int
    analysed: int
    waiting: int
    failed: int
    test_only: int


def _only(mailbox: uuid.UUID | None) -> list[Any]:
    return [] if mailbox is None else [ConnectedAccount.id == mailbox]


class EmailRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def known(self, account_id: uuid.UUID, message_ids: Iterable[str]) -> set[str]:
        found = await self._session.scalars(
            select(Email.gmail_message_id).where(
                Email.connected_account_id == account_id,
                Email.gmail_message_id.in_(list(message_ids)),
            )
        )
        return set(found)

    async def add(self, **values: Any) -> uuid.UUID | None:
        """Returns None when this message is already stored."""
        added: uuid.UUID | None = await self._session.scalar(
            insert(Email)
            .values(**values)
            .on_conflict_do_nothing(index_elements=["connected_account_id", "gmail_message_id"])
            .returning(Email.id)
        )
        return added

    async def sender_id(self, user_id: uuid.UUID, address: str, name: str) -> uuid.UUID:
        """Find the address, or add it with a new contact."""
        query = select(EmailAddress.id).where(
            EmailAddress.user_id == user_id, EmailAddress.address == address
        )
        found: uuid.UUID | None = await self._session.scalar(query)
        if found is not None:
            return found
        contact = Contact(user_id=user_id, display_name=name)
        self._session.add(contact)
        await self._session.flush()
        added: uuid.UUID | None = await self._session.scalar(
            insert(EmailAddress)
            .values(user_id=user_id, contact_id=contact.id, address=address, display_name=name)
            .on_conflict_do_nothing(index_elements=["user_id", "address"])
            .returning(EmailAddress.id)
        )
        if added is not None:
            return added
        # Another job added it at the same moment
        await self._session.execute(delete(Contact).where(Contact.id == contact.id))
        return (await self._session.scalars(query)).one()

    async def written_to(self, user_id: uuid.UUID, address: str, period: timedelta) -> int:
        """How often the owner wrote to this address lately."""
        count = await self._session.scalar(
            select(func.count())
            .select_from(Email)
            .join(ConnectedAccount, ConnectedAccount.id == Email.connected_account_id)
            .where(
                ConnectedAccount.user_id == user_id,
                Email.direction == Direction.OUTGOING,
                Email.recipients.contains([address]),
                Email.received_at > func.now() - period,
            )
        )
        return count or 0

    async def save_summary(self, email_id: uuid.UUID, **values: Any) -> None:
        await self._session.execute(
            insert(EmailSummary)
            .values(email_id=email_id, **values)
            .on_conflict_do_update(
                index_elements=["email_id"], set_={**values, "updated_at": func.now()}
            )
        )

    async def get(self, email_id: uuid.UUID, user_id: uuid.UUID) -> EmailRow | None:
        row = (await self._session.execute(self._rows(user_id).where(Email.id == email_id))).first()
        return EmailRow(*row) if row else None

    async def page(
        self,
        user_id: uuid.UUID,
        chosen: EmailFilter,
        after: tuple[datetime, uuid.UUID] | None,
        limit: int,
    ) -> list[EmailRow]:
        """Incoming mail, newest first."""
        query = self._rows(user_id, chosen.mailbox).where(Email.direction == Direction.INCOMING)
        if chosen.only_analysed:
            query = query.where(EmailSummary.id.is_not(None))
        if chosen.priority is not None:
            query = query.where(final_priority == chosen.priority)
        if chosen.requires_reply is not None:
            waiting = and_(ASKS_FOR_REPLY, ~self._replied())
            query = query.where(waiting if chosen.requires_reply else ~waiting)
        if chosen.sender is not None:
            query = query.where(
                or_(
                    EmailAddress.address.icontains(chosen.sender, autoescape=True),
                    EmailAddress.display_name.icontains(chosen.sender, autoescape=True),
                )
            )
        if chosen.q is not None:
            query = query.where(
                or_(
                    Email.subject.icontains(chosen.q, autoescape=True),
                    Email.body_text.icontains(chosen.q, autoescape=True),
                )
            )
        if chosen.received_from is not None:
            query = query.where(Email.received_at >= chosen.received_from)
        if chosen.received_to is not None:
            query = query.where(Email.received_at < chosen.received_to)
        if after is not None:
            query = query.where(tuple_(Email.received_at, Email.id) < tuple_(*after))
        query = query.order_by(Email.received_at.desc(), Email.id.desc()).limit(limit)
        return [EmailRow(*row) for row in await self._session.execute(query)]

    async def search(self, user_id: uuid.UUID, words: list[str], limit: int) -> list[EmailRow]:
        """Mail that contains any of the words. The more it contains, the earlier it comes."""
        fields = (
            Email.subject,
            Email.body_text,
            EmailSummary.summary,
            EmailAddress.display_name,
            EmailAddress.address,
            ConnectedAccount.external_account_id,
        )
        found = [
            or_(*(func.coalesce(field, "").icontains(word, autoescape=True) for field in fields))
            for word in words
        ]
        if not found:
            return []
        score = sum((case((match, 1), else_=0) for match in found), start=literal(0))
        query = (
            self._rows(user_id)
            .where(Email.direction == Direction.INCOMING, or_(*found))
            .order_by(score.desc(), Email.received_at.desc(), Email.id.desc())
            .limit(limit)
        )
        return [EmailRow(*row) for row in await self._session.execute(query)]

    async def by_label(self, user_id: uuid.UUID, labels: list[str]) -> list[EmailRow]:
        """Mail named by the assistant as "mail-" and the first 8 characters of its ID."""
        name = func.concat("mail-", func.left(cast(Email.id, String), 8))
        query = self._rows(user_id).where(name.in_(labels)).order_by(Email.received_at.desc())
        return [EmailRow(*row) for row in await self._session.execute(query)]

    async def counts(
        self,
        user_id: uuid.UUID,
        since: datetime,
        today: datetime,
        mailbox: uuid.UUID | None = None,
    ) -> EmailCounts:
        def count(*conditions: Any) -> Any:
            return func.count().filter(*conditions)

        analysed = EmailSummary.id.is_not(None)
        finished = Email.processing_status == ProcessingStatus.ANALYSED
        query = self._incoming(
            user_id,
            mailbox,
            since,
            func.count(),
            count(Email.received_at >= today),
            count(final_priority == Priority.URGENT),
            count(final_priority == Priority.IMPORTANT),
            count(ASKS_FOR_REPLY, ~self._replied()),
            count(analysed),
            count(Email.processing_status == ProcessingStatus.PENDING),
            count(Email.processing_status == ProcessingStatus.FAILED),
            count(finished, ~analysed),
        )
        [row] = await self._figures(query)
        return EmailCounts(*row)

    async def by_day(
        self, user_id: uuid.UUID, mailbox: uuid.UUID | None, since: datetime, timezone: str
    ) -> dict[date, int]:
        day = func.date(func.timezone(timezone, Email.received_at))
        query = self._incoming(user_id, mailbox, since, day, func.count()).group_by(day)
        return {row[0]: row[1] for row in await self._figures(query)}

    async def by_category(
        self, user_id: uuid.UUID, mailbox: uuid.UUID | None, since: datetime
    ) -> dict[str, int]:
        """Gmail's own sorting, which needs no language model. Other mailboxes have none."""
        category = case(
            *((Email.labels.contains([f"CATEGORY_{name}"]), name) for name in GMAIL_CATEGORIES),
            else_="PRIMARY",
        )
        query = self._incoming(user_id, mailbox, since, category, func.count())
        query = query.where(ConnectedAccount.provider == Provider.GMAIL).group_by(category)
        return {row[0]: row[1] for row in await self._figures(query)}

    async def top_senders(
        self, user_id: uuid.UUID, mailbox: uuid.UUID | None, since: datetime, limit: int
    ) -> list[tuple[EmailAddress, int]]:
        query = (
            self._incoming(user_id, mailbox, since, EmailAddress, func.count())
            .group_by(EmailAddress.id)
            .order_by(func.count().desc(), func.max(Email.received_at).desc())
            .limit(limit)
        )
        return [(row[0], row[1]) for row in await self._figures(query)]

    async def needing_attention(
        self, user_id: uuid.UUID, mailbox: uuid.UUID | None, since: datetime, limit: int
    ) -> list[EmailRow]:
        """Urgent mail first, then important mail and questions, without what was answered."""
        urgent = final_priority == Priority.URGENT
        query = (
            self._rows(user_id, mailbox)
            .where(
                Email.received_at >= since,
                or_(urgent, final_priority == Priority.IMPORTANT, ASKS_FOR_REPLY),
                ~self._replied(),
            )
            .order_by(urgent.desc(), Email.received_at.desc(), Email.id.desc())
            .limit(limit)
        )
        return [EmailRow(*row) for row in await self._session.execute(query)]

    async def upcoming(
        self, user_id: uuid.UUID, mailbox: uuid.UUID | None, limit: int
    ) -> list[EmailRow]:
        query = (
            self._rows(user_id, mailbox)
            .where(EmailSummary.deadline >= func.now(), final_priority != Priority.SPAM)
            .order_by(EmailSummary.deadline, Email.id)
            .limit(limit)
        )
        return [EmailRow(*row) for row in await self._session.execute(query)]

    async def newly_urgent(self, user_id: uuid.UUID, since: datetime) -> list[EmailRow]:
        """Unanswered urgent mail that the owner may not know of yet. Not what they called
        urgent themselves, nor what was there when they made a rule for the sender."""
        query = self._rows(user_id).where(
            Email.direction == Direction.INCOMING,
            Email.received_at >= since,
            Email.owner_priority.is_(None),
            final_priority == Priority.URGENT,
            or_(EmailAddress.rule_set_at.is_(None), EmailAddress.rule_set_at < Email.created_at),
            ~self._replied(),
        )
        return [EmailRow(*row) for row in await self._session.execute(query)]

    async def due_without_task(
        self, user_id: uuid.UUID, start: datetime, end: datetime
    ) -> list[EmailRow]:
        """Unanswered mail with a deadline in this time. Where it became a task, the task
        counts instead, because the owner may have finished or moved it."""
        query = self._rows(user_id).where(
            EmailSummary.deadline.between(start, end),
            final_priority != Priority.SPAM,
            ~self._replied(),
            ~exists().where(Task.source_email_id == Email.id),
        )
        return [EmailRow(*row) for row in await self._session.execute(query)]

    async def forget_samples(self) -> list[uuid.UUID]:
        """Delete canned summaries and mark their mail as waiting. Returns the newest mail
        first."""
        removed = await self._session.scalars(
            delete(EmailSummary)
            .where(EmailSummary.model == SAMPLE_MODEL)
            .returning(EmailSummary.email_id)
        )
        email_ids = list(removed)
        if not email_ids:
            return []
        await self._session.execute(
            update(Email)
            .where(Email.id.in_(email_ids))
            .values(processing_status=ProcessingStatus.PENDING)
        )
        ordered = select(Email.id).where(Email.id.in_(email_ids)).order_by(Email.received_at.desc())
        return list(await self._session.scalars(ordered))

    async def _figures(self, query: Any) -> list[Any]:
        return list(await self._session.execute(query))

    @staticmethod
    def _incoming(
        user_id: uuid.UUID, mailbox: uuid.UUID | None, since: datetime, *columns: Any
    ) -> Select[Any]:
        """Figures about the mail received since a moment."""
        return (
            select(*columns)
            .select_from(Email)
            .join(ConnectedAccount, ConnectedAccount.id == Email.connected_account_id)
            .join(EmailAddress, EmailAddress.id == Email.sender_id)
            .outerjoin(EmailSummary, REAL_SUMMARY)
            .where(
                ConnectedAccount.user_id == user_id,
                *_only(mailbox),
                Email.direction == Direction.INCOMING,
                Email.received_at >= since,
            )
        )

    @staticmethod
    def _replied() -> Any:
        """The owner wrote in the same conversation later."""
        answer = aliased(Email)
        return exists().where(
            answer.connected_account_id == Email.connected_account_id,
            answer.gmail_thread_id == Email.gmail_thread_id,
            answer.direction == Direction.OUTGOING,
            answer.received_at > Email.received_at,
        )

    def _rows(
        self, user_id: uuid.UUID, mailbox: uuid.UUID | None = None
    ) -> Select[Email, EmailAddress, EmailSummary | None, bool, str]:
        return (
            select(
                Email,
                EmailAddress,
                EmailSummary,
                self._replied(),
                ConnectedAccount.external_account_id,
            )
            .join(ConnectedAccount, ConnectedAccount.id == Email.connected_account_id)
            .join(EmailAddress, EmailAddress.id == Email.sender_id)
            .outerjoin(EmailSummary, REAL_SUMMARY)
            .where(ConnectedAccount.user_id == user_id, *_only(mailbox))
        )

    async def delete_before(self, user_id: uuid.UUID, limit: datetime, most: int) -> int:
        """Delete the oldest mail with its summaries. Tasks that came from it stay."""
        old = (
            await self._session.scalars(
                select(Email.id)
                .join(ConnectedAccount, ConnectedAccount.id == Email.connected_account_id)
                .where(ConnectedAccount.user_id == user_id, Email.received_at < limit)
                .order_by(Email.received_at)
                .limit(most)
                .with_for_update(of=Email, skip_locked=True)
            )
        ).all()
        if old:
            await self._session.execute(
                update(Task).where(Task.source_email_id.in_(old)).values(source_email_id=None)
            )
            await self._session.execute(delete(EmailSummary).where(EmailSummary.email_id.in_(old)))
            await self._session.execute(delete(Email).where(Email.id.in_(old)))
        return len(old)
