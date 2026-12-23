"""Routing shared by workflows."""

from typing import Literal

from app.graph.state import AgentState

MAX_GENERATION_ATTEMPTS = 2


def after_generation(state: AgentState) -> Literal["valid", "repair", "failed"]:
    if state.get("error") is None:
        return "valid"
    return "repair" if state.get("attempts", 0) < MAX_GENERATION_ATTEMPTS else "failed"


def after_decision(state: AgentState) -> Literal["approved", "not_approved"]:
    return "approved" if state.get("decision") == "APPROVED" else "not_approved"
