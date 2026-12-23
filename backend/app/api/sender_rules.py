import uuid
from http import HTTPStatus

from fastapi import APIRouter

from app.api.dependencies import CurrentUserId, SessionDep
from app.schemas.sender_rule import SenderRuleList, SenderRuleResponse, SenderRuleUpdate
from app.services.sender_rules import SenderRuleService

router = APIRouter(prefix="/sender-rules", tags=["sender rules"])


@router.get("", summary="Senders whose mail always gets the same priority")
async def list_rules(session: SessionDep, user_id: CurrentUserId) -> SenderRuleList:
    rules = await SenderRuleService(session).list(user_id)
    return SenderRuleList(items=[SenderRuleResponse.from_rule(rule) for rule in rules])


@router.put("", summary="Set the priority of all mail from an address, stored mail included")
async def set_rule(
    body: SenderRuleUpdate, session: SessionDep, user_id: CurrentUserId
) -> SenderRuleResponse:
    return SenderRuleResponse.from_rule(
        await SenderRuleService(session).set(user_id, body.address, body.priority)
    )


@router.delete("/{rule_id}", status_code=HTTPStatus.NO_CONTENT)
async def remove_rule(rule_id: uuid.UUID, session: SessionDep, user_id: CurrentUserId) -> None:
    await SenderRuleService(session).remove(user_id, rule_id)
