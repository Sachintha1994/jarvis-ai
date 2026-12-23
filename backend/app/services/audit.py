import uuid
from enum import StrEnum
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.models import AuditLog


class Actor(StrEnum):
    OWNER = "OWNER"
    SYSTEM = "SYSTEM"


def record_audit(
    session: AsyncSession,
    *,
    user_id: uuid.UUID,
    actor: Actor,
    action: str,
    entity_type: str,
    entity_id: uuid.UUID | None = None,
    detail: dict[str, Any] | None = None,
    ip_address: str | None = None,
) -> None:
    """Add an entry to the caller's transaction, so it is saved only if the change is.

    `detail` must not contain message content.
    """
    session.add(
        AuditLog(
            user_id=user_id,
            actor=actor,
            action=action,
            entity_type=entity_type,
            entity_id=entity_id,
            detail=detail or {},
            ip_address=ip_address,
        )
    )
