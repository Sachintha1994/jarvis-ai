from dataclasses import dataclass
from typing import Any, TypedDict
from uuid import UUID


class AgentError(TypedDict):
    code: str
    detail: str


class ProposedAction(TypedDict):
    type: str
    payload: dict[str, Any]


class AgentState(TypedDict, total=False):
    """Saved after every step, so it holds IDs and results but never message bodies.

    Values must be plain JSON types. Workflows extend this with their own fields.
    """

    user_id: str
    subject_id: str
    attempts: int
    result: dict[str, Any] | None
    model: str
    error: AgentError | None
    action: ProposedAction | None
    approval_id: str | None
    decision: str | None
    # The assistant's searches so far
    searches: list[str]


@dataclass(frozen=True)
class RunContext:
    """Facts about the current run. Not saved: a retry has its own."""

    job_id: UUID
    thread_id: str
