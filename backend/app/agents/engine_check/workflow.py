"""A self-check that uses every part of the engine on a made-up message.

It is the smallest workflow with a model call, routing, approval and an action.
The approved action only writes an audit entry.
"""

import uuid
from typing import Literal

from langgraph.graph import END, START, StateGraph
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.engine_check.prompts import INSTRUCTIONS, SAMPLES, VERSION
from app.graph.edges import after_decision, after_generation
from app.graph.nodes import (
    LLM_RETRY,
    NodeUpdate,
    create_approval,
    execute_action,
    generate,
    wait_for_decision,
)
from app.graph.state import AgentState, RunContext
from app.graph.workflow import Builder
from app.integrations.llm.base import Prompt
from app.services.actions import Action
from app.services.approvals import ApprovalExecutor
from app.services.audit import Actor, record_audit
from app.services.llm import LLMService

NAME = "engine_check"


class MessageCheck(BaseModel):
    urgency: Literal["URGENT", "ROUTINE"]
    reason: str = Field(max_length=300)
    follow_up: str | None = Field(default=None, max_length=300)


class RecordFollowUp(BaseModel):
    follow_up: str = Field(max_length=300)


async def _record_follow_up(
    session: AsyncSession, user_id: uuid.UUID, payload: RecordFollowUp
) -> None:
    record_audit(
        session,
        user_id=user_id,
        actor=Actor.SYSTEM,
        action="engine_check.recorded",
        entity_type="engine_check",
        detail={"follow_up_length": len(payload.follow_up)},
    )


RECORD_FOLLOW_UP = Action("RECORD_FOLLOW_UP", RecordFollowUp, _record_follow_up)


async def load_prompt(state: AgentState) -> Prompt:
    return Prompt(
        version=VERSION,
        instructions=INSTRUCTIONS,
        content=SAMPLES[state["subject_id"]],
        made_up=True,
    )


def by_urgency(state: AgentState) -> Literal["valid", "repair", "failed", "propose"]:
    route = after_generation(state)
    result = state.get("result")
    if route == "valid" and result and result["urgency"] == "URGENT":
        return "propose"
    return route


async def propose_action(state: AgentState) -> NodeUpdate:
    """Choose the action and its approval ID. Saved before anything is written, so a
    retry of the next step reuses the same ID."""
    result = state.get("result") or {}
    return {
        "action": {
            "type": RECORD_FOLLOW_UP.name,
            "payload": {"follow_up": result.get("follow_up") or "Look at this message"},
        },
        "approval_id": str(uuid.uuid4()),
    }


def build(llm: LLMService, approvals: ApprovalExecutor) -> Builder:
    graph: Builder = StateGraph(AgentState, context_schema=RunContext)
    graph.add_node(
        "analyse",
        generate(llm, step="engine_check.analyse", schema=MessageCheck, load_prompt=load_prompt),
        retry_policy=LLM_RETRY,
    )
    graph.add_node("propose_action", propose_action)
    graph.add_node("create_approval", create_approval(approvals))
    graph.add_node("wait_for_decision", wait_for_decision)
    graph.add_node("execute_action", execute_action(approvals))

    graph.add_edge(START, "analyse")
    graph.add_conditional_edges(
        "analyse",
        by_urgency,
        {"propose": "propose_action", "repair": "analyse", "valid": END, "failed": END},
    )
    graph.add_edge("propose_action", "create_approval")
    graph.add_edge("create_approval", "wait_for_decision")
    graph.add_conditional_edges(
        "wait_for_decision",
        after_decision,
        {"approved": "execute_action", "not_approved": END},
    )
    graph.add_edge("execute_action", END)
    return graph
