"""Answers one question from the owner.

The model may search the mail twice and propose one change. A proposed change is stored
exactly as it will run, and runs only after the owner approves it.
"""

import uuid
from typing import Literal

from langgraph.graph import END, START, StateGraph
from langgraph.runtime import Runtime

from app.agents.assistant.prompts import VERSION, build_prompt
from app.agents.assistant.schemas import AssistantAnswer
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
from app.repositories.assistant import CHAT_JOB
from app.services.approvals import ApprovalExecutor
from app.services.assistant import MAX_SEARCHES, AssistantStore, without_labels
from app.services.llm import LLMService

NAME = CHAT_JOB
ASK_FIRST = "I can do this for you. Nothing changes until you say yes."
WHICH_TASK = "I am not sure which task you mean. You can tick it off on the Tasks screen."
NO_ANSWER = "I could not work out an answer to that. Please ask it in another way."

__all__ = ["NAME", "VERSION", "build"]


def _ids(state: AgentState) -> tuple[uuid.UUID, uuid.UUID]:
    return uuid.UUID(state["subject_id"]), uuid.UUID(state["user_id"])


def after_thinking(state: AgentState) -> Literal["search", "answer", "repair"]:
    route = after_generation(state)
    if route == "repair":
        return "repair"
    wanted = (state.get("result") or {}).get("search")
    if wanted and len(state.get("searches", [])) < MAX_SEARCHES:
        return "search"
    return "answer"


def build(llm: LLMService, approvals: ApprovalExecutor, store: AssistantStore) -> Builder:
    async def load_prompt(state: AgentState) -> Prompt:
        searches = state.get("searches", [])
        return build_prompt(await store.load(*_ids(state), searches), searches)

    async def note_search(state: AgentState) -> NodeUpdate:
        wanted = (state.get("result") or {})["search"]
        return {"searches": [*state.get("searches", []), wanted], "result": None, "attempts": 0}

    async def choose_action(state: AgentState) -> NodeUpdate:
        """Saved before anything is written, so a retry of the next step reuses the ID."""
        answer = AssistantAnswer.model_validate(state.get("result") or {})
        proposal = await store.proposal(uuid.UUID(state["user_id"]), answer)
        if proposal is None:
            return {"action": None, "approval_id": None}
        return {
            "action": {"type": proposal.type, "payload": proposal.payload},
            "approval_id": str(uuid.uuid4()),
        }

    async def save(state: AgentState, *, runtime: Runtime[RunContext]) -> NodeUpdate:
        answer = AssistantAnswer.model_validate(state.get("result") or {})
        approval_id = state.get("approval_id")
        reply = without_labels(answer.reply) or NO_ANSWER
        # Models like to say that a change is already made, so these words are not theirs
        if approval_id:
            reply = ASK_FIRST
        elif answer.action == "COMPLETE_TASK":
            reply = WHICH_TASK
        await store.save(
            *_ids(state),
            reply=reply,
            sources=[] if approval_id else answer.sources,
            approval_id=uuid.UUID(approval_id) if approval_id else None,
        )
        return {}

    def proposed(state: AgentState) -> Literal["yes", "no"]:
        return "yes" if state.get("approval_id") else "no"

    graph: Builder = StateGraph(AgentState, context_schema=RunContext)
    graph.add_node(
        "think",
        generate(llm, step=f"{NAME}.think", schema=AssistantAnswer, load_prompt=load_prompt),
        retry_policy=LLM_RETRY,
    )
    graph.add_node("note_search", note_search)
    graph.add_node("choose_action", choose_action)
    graph.add_node("create_approval", create_approval(approvals))
    graph.add_node("save", save)
    graph.add_node("wait_for_decision", wait_for_decision)
    graph.add_node("execute_action", execute_action(approvals))

    graph.add_edge(START, "think")
    graph.add_conditional_edges(
        "think",
        after_thinking,
        {"search": "note_search", "answer": "choose_action", "repair": "think"},
    )
    graph.add_edge("note_search", "think")
    graph.add_conditional_edges("choose_action", proposed, {"yes": "create_approval", "no": "save"})
    graph.add_edge("create_approval", "save")
    graph.add_conditional_edges("save", proposed, {"yes": "wait_for_decision", "no": END})
    graph.add_conditional_edges(
        "wait_for_decision",
        after_decision,
        {"approved": "execute_action", "not_approved": END},
    )
    graph.add_edge("execute_action", END)
    return graph
