import uuid
from typing import Annotated, Self

from pydantic import BaseModel, ConfigDict, StringConstraints

from app.models import Priority
from app.repositories.sender_rules import SenderRule
from app.schemas.email import SenderResponse


class SenderRuleUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    address: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=320)]
    priority: Priority


class SenderRuleResponse(BaseModel):
    id: uuid.UUID
    sender: SenderResponse
    priority: Priority
    # Stored mail that it applies to
    email_count: int

    @classmethod
    def from_rule(cls, rule: SenderRule) -> Self:
        return cls(
            id=rule.sender.id,
            sender=SenderResponse(name=rule.sender.display_name, address=rule.sender.address),
            priority=Priority(rule.sender.rule_priority or ""),
            email_count=rule.email_count,
        )


class SenderRuleList(BaseModel):
    items: list[SenderRuleResponse]
