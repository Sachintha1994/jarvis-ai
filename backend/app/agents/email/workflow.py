"""Analyses one email: priority, summary, action items, deadline, and whether to reply.

The model has no tools here, so a hostile email can at worst get a wrong label.
"""

import uuid

from langgraph.graph import END, START, StateGraph
from langgraph.runtime import Runtime

from app.agents.email.prompts import VERSION, build_prompt
from app.agents.email.schemas import EmailAnalysis
from app.graph.edges import after_generation
from app.graph.nodes import LLM_RETRY, NodeUpdate, generate
from app.graph.state import AgentState, RunContext
from app.graph.workflow import Builder
from app.integrations.llm.base import Prompt
from app.services.email_analysis import EmailAnalysisStore
from app.services.llm import LLMService

NAME = "email_analysis"


def _ids(state: AgentState) -> tuple[uuid.UUID, uuid.UUID]:
    return uuid.UUID(state["subject_id"]), uuid.UUID(state["user_id"])


def build(llm: LLMService, store: EmailAnalysisStore) -> Builder:
    async def load_prompt(state: AgentState) -> Prompt:
        return build_prompt(await store.load(*_ids(state)))

    async def save(state: AgentState, *, runtime: Runtime[RunContext]) -> NodeUpdate:
        analysis = EmailAnalysis.model_validate(state.get("result"))
        await store.save(
            *_ids(state), analysis, model=state.get("model", ""), prompt_version=VERSION
        )
        return {}

    async def mark_failed(state: AgentState, *, runtime: Runtime[RunContext]) -> NodeUpdate:
        await store.mark_failed(*_ids(state))
        return {}

    graph: Builder = StateGraph(AgentState, context_schema=RunContext)
    graph.add_node(
        "analyse",
        generate(llm, step=f"{NAME}.analyse", schema=EmailAnalysis, load_prompt=load_prompt),
        retry_policy=LLM_RETRY,
    )
    graph.add_node("save", save)
    graph.add_node("mark_failed", mark_failed)
    graph.add_edge(START, "analyse")
    graph.add_conditional_edges(
        "analyse",
        after_generation,
        {"valid": "save", "repair": "analyse", "failed": "mark_failed"},
    )
    graph.add_edge("save", END)
    graph.add_edge("mark_failed", END)
    return graph
