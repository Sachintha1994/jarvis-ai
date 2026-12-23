import uuid
from typing import Annotated

from fastapi import APIRouter, Query

from app.api.dependencies import CurrentUserId, SessionDep
from app.models import ApprovalStatus
from app.schemas.approval import ApprovalList, ApprovalResponse, DecisionRequest
from app.services.approvals import ApprovalService

router = APIRouter(prefix="/approvals", tags=["approvals"])


@router.get("", summary="Newest first")
async def list_approvals(
    session: SessionDep,
    user_id: CurrentUserId,
    status: ApprovalStatus | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
) -> ApprovalList:
    approvals = await ApprovalService(session).list_recent(user_id, status, limit)
    return ApprovalList(items=[ApprovalResponse.model_validate(item) for item in approvals])


@router.post("/{approval_id}/decision", summary="Approve or reject, once")
async def decide(
    approval_id: uuid.UUID, body: DecisionRequest, session: SessionDep, user_id: CurrentUserId
) -> ApprovalResponse:
    approval = await ApprovalService(session).decide(approval_id, user_id, body.decision)
    return ApprovalResponse.model_validate(approval)
