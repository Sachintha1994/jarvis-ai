"""Copies new mail into the database. Safe to stop and repeat at any point."""

import uuid
from datetime import UTC, datetime, timedelta
from itertools import batched

from app.core.config import LLMProvider, Settings
from app.core.errors import ConflictError
from app.core.logging import get_logger
from app.database.session import Database
from app.integrations.mail import MailSource, MailUnauthorizedError
from app.models import AccountStatus, ConnectedAccount, Direction, ProcessingStatus
from app.repositories.accounts import AccountRepository
from app.repositories.emails import EmailRepository
from app.repositories.jobs import JobRepository
from app.services.delivery import SUBJECT as BRIEFING_SUBJECT
from app.services.email_analysis import PROMOTION_LABEL
from app.services.jobs import enqueue
from app.services.mailboxes import Mailboxes

logger = get_logger(__name__)

# The name from when Gmail was the only kind. Stored jobs use it.
SYNC_JOB = "gmail_sync"
ANALYSIS_JOB = "email_analysis"
# With growing waits this keeps trying for several hours
ANALYSIS_ATTEMPTS = 12
# Fetching takes seconds and the model a minute for each email, so new mail is fetched before
# the model goes on reading. Questions and briefings, which someone waits for, still go first.
SYNC_PRIORITY = 1
FULL_SYNC_MAX_DAYS = 30
IGNORED_LABELS = {"DRAFT", "CHAT", "SPAM", "TRASH"}


class MailSync:
    def __init__(self, database: Database, settings: Settings, mailboxes: Mailboxes) -> None:
        self._database = database
        self._settings = settings
        self._mailboxes = mailboxes

    async def queue_due(self) -> int:
        async with self._database.session() as session:
            due = await AccountRepository(session).due_for_sync(self._settings.gmail_address)
        for account_id in due:
            await self._queue(account_id)
        return len(due)

    async def read_samples_again(self) -> int:
        """After a real model is switched on, let it read the mail that only has canned
        summaries. The newest mail goes first."""
        if self._settings.llm_provider is LLMProvider.SAMPLE:
            return 0
        async with self._database.session() as session:
            email_ids = await EmailRepository(session).forget_samples()
            jobs, now = JobRepository(session), datetime.now(UTC)
            for place, email_id in enumerate(reversed(email_ids)):
                run_at = now - timedelta(milliseconds=place)
                await jobs.run_again(ANALYSIS_JOB, str(email_id), run_at)
            await session.commit()
        return len(email_ids)

    async def request(self, user_id: uuid.UUID) -> list[uuid.UUID]:
        """Sync every mailbox now, and retry mail that is still waiting for analysis."""
        async with self._database.session() as session:
            connected = await AccountRepository(session).connected(user_id)
            if not connected:
                raise ConflictError("No mailbox is connected. Connect one under Integrations.")
            active = [account.id for account in connected if account.status == AccountStatus.ACTIVE]
            if not active:
                raise ConflictError("Your mailbox needs a new sign-in. Open Integrations.")
            await JobRepository(session).restart(ANALYSIS_JOB, user_id)
            await session.commit()
        return [await self._queue(account_id) for account_id in active]

    async def _queue(self, account_id: uuid.UUID) -> uuid.UUID:
        """Add a sync job, or bring forward the one that is already waiting."""
        async with self._database.session() as session:
            # The lock stops two callers from both finding no job
            account = await AccountRepository(session).lock(account_id)
            payload = {"account_id": str(account_id)}
            jobs = JobRepository(session)
            job_id = await jobs.find_active(SYNC_JOB, payload)
            if job_id is None:
                job_id = await enqueue(
                    session,
                    user_id=account.user_id,
                    kind=SYNC_JOB,
                    payload=payload,
                    priority=SYNC_PRIORITY,
                )
            else:
                await jobs.run_now(job_id, SYNC_PRIORITY)
            account.next_sync_at = datetime.now(UTC) + timedelta(
                minutes=self._settings.gmail_sync_minutes
            )
            await session.commit()
            return job_id

    async def run(self, account_id: uuid.UUID) -> None:
        started = datetime.now(UTC)
        async with self._database.session() as session:
            account = await session.get_one(ConnectedAccount, account_id)
        days = self._settings.gmail_first_sync_days
        if account.last_synced_at is not None:
            days = min((started - account.last_synced_at).days + 1, FULL_SYNC_MAX_DAYS)
        stored = 0
        try:
            async with self._mailboxes.open(account_id) as source:
                message_ids, cursor = await source.find_new(account.sync_cursor, days)
                for batch in batched(message_ids, 100, strict=False):
                    async with self._database.session() as session:
                        known = await EmailRepository(session).known(account_id, batch)
                    for message_id in batch:
                        if message_id not in known:
                            stored += await self._store(source, account, message_id)
        except MailUnauthorizedError:
            await self._mailboxes.drop_access_token(account_id)
            raise
        async with self._database.session() as session:
            # Saved last, so a sync that was cut short starts from the same place
            await AccountRepository(session).save_progress(account_id, cursor, started)
            await session.commit()
        logger.info("mail_synced", provider=account.provider, found=len(message_ids), stored=stored)

    async def _store(self, source: MailSource, account: ConnectedAccount, message_id: str) -> bool:
        parsed = await source.message(message_id)
        if parsed is None:
            return False
        if IGNORED_LABELS.intersection(parsed.labels):
            return False
        if (
            # Only the mailbox itself can put this label there
            "SENT" in parsed.labels
            and parsed.sender_address == account.external_account_id
            and parsed.subject.startswith(BRIEFING_SUBJECT)
        ):
            return False
        sent = "SENT" in parsed.labels and "INBOX" not in parsed.labels
        async with self._database.session() as session:
            emails = EmailRepository(session)
            email_id = await emails.add(
                connected_account_id=account.id,
                sender_id=await emails.sender_id(
                    account.user_id, parsed.sender_address, parsed.sender_name
                ),
                direction=Direction.OUTGOING if sent else Direction.INCOMING,
                gmail_message_id=parsed.message_id,
                gmail_thread_id=parsed.thread_id,
                subject=parsed.subject,
                # Of the owner's own mail, only who, when and the subject are kept
                snippet="" if sent else parsed.snippet,
                body_text=None if sent else parsed.body,
                recipients=parsed.recipients,
                labels=parsed.labels,
                received_at=parsed.received_at,
                processing_status=(
                    ProcessingStatus.NOT_NEEDED if sent else ProcessingStatus.PENDING
                ),
            )
            if email_id is not None and not sent:
                await enqueue(
                    session,
                    user_id=account.user_id,
                    kind=ANALYSIS_JOB,
                    payload={"email_id": str(email_id)},
                    dedupe_key=str(email_id),
                    max_attempts=ANALYSIS_ATTEMPTS,
                    # Offers wait until the mail that may matter has been read
                    priority=-1 if PROMOTION_LABEL in parsed.labels else 0,
                )
            await session.commit()
        return email_id is not None
