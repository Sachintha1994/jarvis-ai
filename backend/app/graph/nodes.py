"""Steps shared by workflows. Each one is safe to run again."""

import uuid
from collections.abc import Awaitable, Callable
from dataclasses import replace
from typing import Any, Protocol

from langgraph.runtime import Runtime
from langgraph.types import RetryPolicy, interrupt
from pydantic import BaseModel

from app.graph.state import AgentState, RunContext
from app.integrations.llm.base import LLMUnavailableError, Prompt
from app.services.approvals import ApprovalExecutor
from app.services.llm import LLMService

type NodeUpdate = dict[str, Any]


class Node(Protocol):
    async def __call__(self, state: AgentState, *, runtime: Runtime[RunContext]) -> NodeUpdate: ...


# Short faults are retried here. Longer ones fail the job, which resumes later from
# the last saved step.
LLM_RETRY = RetryPolicy(max_attempts=3, initial_interval=1.0, retry_on=LLMUnavailableError)


def generate(
    llm: LLMService,
    *,
    step: str,
    schema: type[BaseModel],
    load_prompt: Callable[[AgentState], Awaitable[Prompt]],
) -> Node:
    """Ask the model for a validated answer. After an invalid one, say what was wrong."""

    async def node(state: AgentState, *, runtime: Runtime[RunContext]) -> NodeUpdate:
        prompt = await load_prompt(state)
        previous = state.get("error")
        if previous is not None:
            prompt = replace(
                prompt,
                instructions=f"{prompt.instructions}\n\nYour last answer did not match the "
                f"required format ({previous['detail']}). Answer again in that format.",
            )
        result = await llm.generate(
            job_id=runtime.context.job_id, step=step, prompt=prompt, schema=schema
        )
        attempts = state.get("attempts", 0) + 1
        if result.parsed is None:
            problem = {"code": "invalid_output", "detail": result.problem or "unknown"}
            return {"attempts": attempts, "result": None, "error": problem}
        return {
            "attempts": attempts,
            "result": result.parsed.model_dump(mode="json"),
            "model": result.model,
            "error": None,
        }

    return node


def create_approval(approvals: ApprovalExecutor) -> Node:
    """Store the exact action. An earlier step must have saved `action` and `approval_id`,
    so running this again finds the same approval."""

    async def node(state: AgentState, *, runtime: Runtime[RunContext]) -> NodeUpdate:
        action, approval_id = state.get("action"), state.get("approval_id")
        if action is None or approval_id is None:
            raise ValueError("create_approval needs an action and an approval_id")
        await approvals.request(
            approval_id=uuid.UUID(approval_id),
            user_id=uuid.UUID(state["user_id"]),
            thread_id=runtime.context.thread_id,
            action_type=action["type"],
            payload=action["payload"],
        )
        return {}

    return node


async def wait_for_decision(state: AgentState) -> NodeUpdate:
    """Stop until the owner decides. This runs again from its start when resumed,
    so it must do nothing else."""
    decision = interrupt({"approval_id": state.get("approval_id")})
    return {"decision": decision}


def execute_action(approvals: ApprovalExecutor) -> Node:
    async def node(state: AgentState, *, runtime: Runtime[RunContext]) -> NodeUpdate:
        approval_id = state.get("approval_id")
        if approval_id is None:
            raise ValueError("execute_action needs an approval_id")
        await approvals.execute(uuid.UUID(approval_id), uuid.UUID(state["user_id"]))
        return {}

    return node
