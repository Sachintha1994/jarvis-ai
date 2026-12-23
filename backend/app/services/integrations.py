import uuid
from dataclasses import dataclass

from sqlalchemy.ext.asyncio import AsyncSession

from app.models import ConnectedAccount, ProcessingLog
from app.repositories.accounts import AccountRepository
from app.repositories.jobs import JobRepository
from app.repositories.processing_logs import ProcessingLogRepository
from app.services.mail_sync import SYNC_JOB


@dataclass(frozen=True)
class Integrations:
    # Each mailbox, and why its last sync failed
    mailboxes: list[tuple[ConnectedAccount, str | None]]
    last_model_call: ProcessingLog | None


class IntegrationService:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def status(self, user_id: uuid.UUID) -> Integrations:
        accounts = await AccountRepository(self._session).connected(user_id)
        jobs = JobRepository(self._session)
        return Integrations(
            mailboxes=[
                (
                    account,
                    await jobs.last_error(SYNC_JOB, user_id, {"account_id": str(account.id)}),
                )
                for account in accounts
            ],
            last_model_call=await ProcessingLogRepository(self._session).latest(user_id),
        )
