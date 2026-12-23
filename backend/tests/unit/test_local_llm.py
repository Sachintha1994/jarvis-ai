import json
from typing import Any

import httpx2
import pytest

from app.agents.email.schemas import EmailAnalysis
from app.core.config import LLMProvider, Settings
from app.integrations.llm.base import (
    LLMRejectedError,
    LLMResult,
    LLMStartingError,
    LLMUnavailableError,
    Prompt,
)
from app.integrations.llm.local import LocalClient

GOOD = {
    "priority": "NORMAL",
    "summary": "News",
    "requires_reply": False,
    "kind": "NEWS",
    "action_items": [],
    "deadline": None,
    "deadline_text": None,
}


def settings(**values: Any) -> Settings:
    return Settings(
        _env_file=None, postgres_password="unused", llm_provider=LLMProvider.LOCAL, **values
    )


async def ask(
    content: str, status: int = 200, sent: list[Any] | None = None
) -> LLMResult[EmailAnalysis]:
    def answer(request: httpx2.Request) -> httpx2.Response:
        if sent is not None:
            sent.append(json.loads(request.content))
        body = {
            "model": "small-model",
            "choices": [{"message": {"content": content}}],
            "usage": {"prompt_tokens": 7, "completion_tokens": 3},
        }
        return httpx2.Response(status, json=body)

    client = LocalClient(settings(), httpx2.MockTransport(answer))
    return await client.generate(Prompt("v", "Rules", "Hostile text"), EmailAnalysis)


async def test_a_valid_answer_is_parsed_and_counted() -> None:
    sent: list[Any] = []
    result = await ask(json.dumps(GOOD), sent=sent)
    assert result.parsed is not None
    assert (result.model, result.input_tokens, result.output_tokens) == ("small-model", 7, 3)
    [system, user] = sent[0]["messages"]
    assert "Hostile" not in system["content"]
    assert "Hostile" in user["content"]
    schema = sent[0]["response_format"]["json_schema"]["schema"]
    assert set(schema["required"]) == set(GOOD)


@pytest.mark.parametrize(
    "content", ["", "not json", "[]", json.dumps(GOOD | {"priority": "secret"})]
)
async def test_a_bad_answer_is_described_without_quoting_it(content: str) -> None:
    result = await ask(content)
    assert result.parsed is None
    assert result.problem
    assert "secret" not in result.problem


@pytest.mark.parametrize(
    ("status", "error"),
    [
        (503, LLMStartingError),
        (500, LLMUnavailableError),
        (429, LLMUnavailableError),
        (400, LLMRejectedError),
    ],
)
async def test_server_errors(status: int, error: type[Exception]) -> None:
    with pytest.raises(error):
        await ask("", status)


async def test_a_stopped_server_is_waited_for() -> None:
    client = LocalClient(settings(local_llm_url="http://127.0.0.1:1"))
    with pytest.raises(LLMStartingError):
        await client.generate(Prompt("v", "i", "c"), EmailAnalysis)


def test_only_gemini_needs_the_paid_tier() -> None:
    assert settings().may_send_real_messages_to_llm
    gemini = settings().model_copy(update={"llm_provider": LLMProvider.GEMINI})
    assert not gemini.may_send_real_messages_to_llm
