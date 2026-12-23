import hashlib
import json
import uuid
from collections.abc import Sequence
from datetime import timedelta
from enum import StrEnum
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import ConflictError, NotFoundError, PermanentJobError
from app.core.logging import get_logger
from app.database.session import Database
from app.models import Approval, ApprovalStatus
from app.repositories.approvals import ApprovalRepository
from app.services.actions import ActionRegistry
from app.services.audit import Actor, record_audit
from app.services.jobs import enqueue

logger = get_logger(__name__)

APPROVAL_LIFETIME = timedelta(hours=24)
RESUME_JOB = "resume_workflow"


class Decision(StrEnum):
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"


class ApprovalNotUsableError(PermanentJobError):
    code = "approval_not_usable"


def hash_payload(action_type: str, payload: dict[str, Any]) -> str:
    canonical = json.dumps([action_type, payload], sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode()).hexdigest()


class ApprovalService:
    """The owner's side: see what is waiting and decide."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session
        self._approvals = ApprovalRepository(session)

    async def list_recent(
        self, user_id: uuid.UUID, status: ApprovalStatus | None, limit: int
    ) -> Sequence[Approval]:
        return await self._approvals.list_recent(user_id, status, limit)

    async def decide(
        self, approval_id: uuid.UUID, user_id: uuid.UUID, decision: Decision
    ) -> Approval:
        approval = await self._approvals.get_for_update(approval_id, user_id)
        if approval is None:
            raise NotFoundError("Approval not found")
        now = await self._approvals.database_time()
        if approval.status == ApprovalStatus.PENDING and approval.expires_at <= now:
            await _expire(self._session, approval)
            await self._session.commit()
            raise ConflictError("This approval has expired")
        if approval.status != ApprovalStatus.PENDING:
            raise ConflictError(f"This approval is already {approval.status.lower()}")

        approval.status = ApprovalStatus(decision.value)
        approval.decided_at = now
        record_audit(
            self._session,
            user_id=user_id,
            actor=Actor.OWNER,
            action=f"approval.{decision.value.lower()}",
            entity_type="approval",
            entity_id=approval.id,
            detail={"action_type": approval.action_type},
        )
        await _enqueue_resume(self._session, approval)
        await self._session.commit()
        await self._session.refresh(approval)
        return approval


class ApprovalExecutor:
    """The workflow's side: ask, and run what was approved."""

    def __init__(self, database: Database, actions: ActionRegistry) -> None:
        self._database = database
        self._actions = actions

    async def request(
        self,
        *,
        approval_id: uuid.UUID,
        user_id: uuid.UUID,
        thread_id: str,
        action_type: str,
        payload: dict[str, Any],
    ) -> None:
        """Safe to repeat with the same ID."""
        cleaned = self._actions.validate(action_type, payload)
        async with self._database.session() as session:
            approvals = ApprovalRepository(session)
            added = await approvals.add_once(
                approval_id,
                user_id=user_id,
                action_type=action_type,
                payload=cleaned,
                payload_sha256=hash_payload(action_type, cleaned),
                graph_thread_id=thread_id,
                expires_at=await approvals.database_time() + APPROVAL_LIFETIME,
            )
            if added:
                record_audit(
                    session,
                    user_id=user_id,
                    actor=Actor.SYSTEM,
                    action="approval.requested",
                    entity_type="approval",
                    entity_id=approval_id,
                    detail={"action_type": action_type},
                )
            await session.commit()

    async def decision_for(self, approval_id: uuid.UUID, user_id: uuid.UUID) -> str:
        """The current status, read from the database rather than carried in the job."""
        async with self._database.session() as session:
            approval = await ApprovalRepository(session).get_for_update(approval_id, user_id)
            if approval is None:
                raise ApprovalNotUsableError("missing")
            return approval.status

    async def execute(self, approval_id: uuid.UUID, user_id: uuid.UUID) -> None:
        """Run the stored payload once. The database decides, not the workflow's state."""
        async with self._database.session() as session:
            approvals = ApprovalRepository(session)
            approval = await approvals.get_for_update(approval_id, user_id)
            if approval is None:
                raise ApprovalNotUsableError("missing")
            if approval.status == ApprovalStatus.EXECUTED:
                return
            if approval.status != ApprovalStatus.APPROVED:
                raise ApprovalNotUsableError(approval.status)
            action_type = approval.action_type
            try:
                if hash_payload(action_type, approval.payload) != approval.payload_sha256:
                    raise ApprovalNotUsableError("payload changed after it was proposed")
                await self._actions.run(session, user_id, action_type, approval.payload)
            except PermanentJobError:
                await session.rollback()
                await self._mark_failed(session, approval_id, user_id)
                raise
            approval.status = ApprovalStatus.EXECUTED
            approval.executed_at = await approvals.database_time()
            record_audit(
                session,
                user_id=user_id,
                actor=Actor.SYSTEM,
                action="approval.executed",
                entity_type="approval",
                entity_id=approval_id,
                detail={"action_type": action_type},
            )
            await session.commit()

    async def _mark_failed(
        self, session: AsyncSession, approval_id: uuid.UUID, user_id: uuid.UUID
    ) -> None:
        approval = await ApprovalRepository(session).get_for_update(approval_id, user_id)
        if approval is not None and approval.status == ApprovalStatus.APPROVED:
            approval.status = ApprovalStatus.FAILED
            record_audit(
                session,
                user_id=user_id,
                actor=Actor.SYSTEM,
                action="approval.failed",
                entity_type="approval",
                entity_id=approval_id,
            )
            await session.commit()

    async def expire_overdue(self) -> int:
        async with self._database.session() as session:
            overdue = await ApprovalRepository(session).lock_expired(limit=100)
            for approval in overdue:
                await _expire(session, approval)
            await session.commit()
            return len(overdue)


async def _expire(session: AsyncSession, approval: Approval) -> None:
    approval.status = ApprovalStatus.EXPIRED
    record_audit(
        session,
        user_id=approval.user_id,
        actor=Actor.SYSTEM,
        action="approval.expired",
        entity_type="approval",
        entity_id=approval.id,
    )
    await _enqueue_resume(session, approval)


async def _enqueue_resume(session: AsyncSession, approval: Approval) -> None:
    await enqueue(
        session,
        user_id=approval.user_id,
        kind=RESUME_JOB,
        payload={"approval_id": str(approval.id), "thread_id": approval.graph_thread_id},
        dedupe_key=str(approval.id),
    )
