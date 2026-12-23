import os

import pytest

from app.graph import workflow
from app.graph.edges import after_decision, after_generation
from app.graph.state import AgentState
from app.services.approvals import hash_payload
from app.worker import backoff

ERROR = {"code": "invalid_output", "detail": "x"}


@pytest.mark.parametrize(
    ("state", "route"),
    [
        ({"attempts": 1, "error": None}, "valid"),
        ({"attempts": 1, "error": ERROR}, "repair"),
        ({"attempts": 2, "error": ERROR}, "failed"),
    ],
)
def test_generation_gets_one_repair(state: AgentState, route: str) -> None:
    assert after_generation(state) == route


@pytest.mark.parametrize("decision", ["REJECTED", "EXPIRED", "PENDING", "yes", None])
def test_only_an_exact_approval_counts(decision: str | None) -> None:
    assert after_decision({"decision": decision}) == "not_approved"
    assert after_decision({"decision": "APPROVED"}) == "approved"


def test_payload_hash_ignores_key_order_but_not_content() -> None:
    assert hash_payload("A", {"x": 1, "y": 2}) == hash_payload("A", {"y": 2, "x": 1})
    assert hash_payload("A", {"x": 1}) != hash_payload("B", {"x": 1})
    assert hash_payload("A", {"x": 1}) != hash_payload("A", {"x": 2})


def test_backoff_grows_and_is_capped() -> None:
    assert 24 <= backoff(1).total_seconds() <= 36
    assert 96 <= backoff(3).total_seconds() <= 144
    assert backoff(50).total_seconds() <= 3600 * 1.2


def test_tracing_to_langsmith_is_off() -> None:
    from langsmith.utils import tracing_is_enabled

    assert workflow.__name__
    assert os.environ["LANGSMITH_TRACING"] == "false"
    assert not tracing_is_enabled()
