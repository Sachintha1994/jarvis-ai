import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import AccountStatus, ConnectedAccount, OAuthToken, Provider, TokenPurpose


class AccountRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def save(
        self, user_id: uuid.UUID, provider: Provider, address: str, **values: Any
    ) -> ConnectedAccount:
        """Add the mailbox, or change one that was here before."""
        account: ConnectedAccount | None = await self._session.scalar(
            insert(ConnectedAccount)
            .values(
                user_id=user_id,
                provider=provider,
                external_account_id=address,
                **values,
            )
            .on_conflict_do_update(
                index_elements=["user_id", "provider", "external_account_id"],
                set_={**values, "next_sync_at": None, "updated_at": func.now()},
            )
            .returning(ConnectedAccount)
            .execution_options(populate_existing=True)
        )
        assert account is not None  # noqa: S101
        return account

    async def connected(self, user_id: uuid.UUID) -> list[ConnectedAccount]:
        """Mailboxes that are connected or waiting for a sign-in, the oldest first."""
        found = await self._session.scalars(
            select(ConnectedAccount)
            .where(
                ConnectedAccount.user_id == user_id,
                ConnectedAccount.provider.in_(Provider),
                ConnectedAccount.status != AccountStatus.DISCONNECTED,
            )
            .order_by(ConnectedAccount.created_at)
        )
        return list(found)

    async def get(self, account_id: uuid.UUID, user_id: uuid.UUID) -> ConnectedAccount | None:
        found: ConnectedAccount | None = await self._session.scalar(
            select(ConnectedAccount).where(
                ConnectedAccount.id == account_id,
                ConnectedAccount.user_id == user_id,
                ConnectedAccount.status != AccountStatus.DISCONNECTED,
            )
        )
        return found

    async def lock(self, account_id: uuid.UUID) -> ConnectedAccount:
        found = await self._session.scalars(
            select(ConnectedAccount).where(ConnectedAccount.id == account_id).with_for_update()
        )
        return found.one()

    async def main(self, user_id: uuid.UUID, address: str) -> ConnectedAccount | None:
        """The mailbox in the settings, once it is connected."""
        found: ConnectedAccount | None = await self._session.scalar(
            select(ConnectedAccount).where(
                ConnectedAccount.user_id == user_id,
                ConnectedAccount.provider == Provider.GMAIL,
                ConnectedAccount.external_account_id == address,
                ConnectedAccount.status != AccountStatus.DISCONNECTED,
            )
        )
        return found

    async def may_send(self, account_id: uuid.UUID) -> bool:
        found = await self._session.scalar(
            select(OAuthToken.id).where(
                OAuthToken.connected_account_id == account_id,
                OAuthToken.purpose == TokenPurpose.SEND,
            )
        )
        return found is not None

    async def lock_token(
        self, account_id: uuid.UUID, purpose: TokenPurpose = TokenPurpose.READ
    ) -> OAuthToken | None:
        found: OAuthToken | None = await self._session.scalar(
            select(OAuthToken)
            .where(OAuthToken.connected_account_id == account_id, OAuthToken.purpose == purpose)
            .with_for_update()
        )
        return found

    async def due_for_sync(self, main_address: str) -> list[uuid.UUID]:
        """Mailboxes that the owner added, and the one in the settings."""
        found = await self._session.scalars(
            select(ConnectedAccount.id).where(
                ConnectedAccount.provider.in_(Provider),
                ConnectedAccount.status == AccountStatus.ACTIVE,
                or_(
                    ConnectedAccount.client_id.is_not(None),
                    ConnectedAccount.provider != Provider.GMAIL,
                    ConnectedAccount.external_account_id == main_address,
                ),
                or_(
                    ConnectedAccount.next_sync_at.is_(None),
                    ConnectedAccount.next_sync_at <= func.now(),
                ),
            )
        )
        return list(found)

    async def overdue(self, since: datetime) -> int:
        """Mailboxes that nobody checked, which means that the worker stands still."""
        found = await self._session.scalar(
            select(func.count())
            .select_from(ConnectedAccount)
            .where(
                ConnectedAccount.status == AccountStatus.ACTIVE,
                ConnectedAccount.next_sync_at < since,
            )
        )
        return found or 0

    async def save_progress(self, account_id: uuid.UUID, cursor: str, synced_at: datetime) -> None:
        account = await self.lock(account_id)
        account.sync_cursor = cursor
        account.last_synced_at = synced_at
