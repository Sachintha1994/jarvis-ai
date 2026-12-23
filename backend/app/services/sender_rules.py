"""The owner's rules: all mail from an address gets the same priority, whatever the model
says. They apply when mail is shown, so mail that is already here follows at once."""

import uuid
from datetime import UTC, datetime

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import NotFoundError
from app.models import Priority
from app.repositories.sender_rules import SenderRule, SenderRuleRepository
from app.services.audit import Actor, record_audit


class SenderRuleService:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session
        self._rules = SenderRuleRepository(session)

    async def list(self, user_id: uuid.UUID) -> list[SenderRule]:
        return await self._rules.list(user_id)

    async def set(self, user_id: uuid.UUID, address: str, priority: Priority) -> SenderRule:
        """Only for someone who has written, so a typing mistake cannot make a dead rule."""
        sender = await self._rules.sender(user_id, address)
        if sender is None:
            raise NotFoundError("No mail from this address")
        sender.rule_priority, sender.rule_set_at = priority, datetime.now(UTC)
        self._audit(user_id, sender.id, "sender_rule.set", {"priority": priority})
        await self._session.commit()
        [rule] = await self._rules.list(user_id, sender.id)
        return rule

    async def remove(self, user_id: uuid.UUID, sender_id: uuid.UUID) -> None:
        sender = await self._rules.sender_by_id(user_id, sender_id)
        if sender is None or sender.rule_priority is None:
            raise NotFoundError("Rule not found")
        sender.rule_priority = sender.rule_set_at = None
        self._audit(user_id, sender.id, "sender_rule.removed", {})
        await self._session.commit()

    def _audit(
        self, user_id: uuid.UUID, sender_id: uuid.UUID, action: str, detail: dict[str, str]
    ) -> None:
        record_audit(
            self._session,
            user_id=user_id,
            actor=Actor.OWNER,
            action=action,
            entity_type="email_address",
            entity_id=sender_id,
            detail=detail,
        )
