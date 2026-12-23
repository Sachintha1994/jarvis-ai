import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict

from app.models import ApprovalStatus
from app.services.approvals import Decision


class ApprovalResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    action_type: str
    payload: dict[str, Any]
    status: ApprovalStatus
    created_at: datetime
    expires_at: datetime
    decided_at: datetime | None
    executed_at: datetime | None


class ApprovalList(BaseModel):
    items: list[ApprovalResponse]


class DecisionRequest(BaseModel):
    decision: Decision
