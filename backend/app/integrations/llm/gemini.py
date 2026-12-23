import asyncio
from typing import Any

import httpx2
from langchain_core.exceptions import (
    ModelAPIError,
    ModelConnectionError,
    ModelError,
    ModelRateLimitError,
    ModelTimeoutError,
)
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from langchain_google_genai import ChatGoogleGenerativeAI
from pydantic import BaseModel, ValidationError

from app.core.config import Settings
from app.integrations.llm.base import (
    NOT_JSON,
    LLMNotConfiguredError,
    LLMRejectedError,
    LLMResult,
    LLMUnavailableError,
    Prompt,
    describe_validation,
)

# Connection failures reach us as plain transport errors, not as LangChain's
_RETRYABLE = (
    ModelAPIError,
    ModelConnectionError,
    ModelRateLimitError,
    ModelTimeoutError,
    httpx2.TransportError,
    TimeoutError,
)


class GeminiClient:
    def __init__(self, settings: Settings, base_url: str | None = None) -> None:
        self._model_name = settings.llm_model
        self._timeout = settings.llm_timeout_seconds
        self._chat = (
            ChatGoogleGenerativeAI(
                model=settings.llm_model,
                api_key=settings.gemini_api_key,
                timeout=settings.llm_timeout_seconds,
                max_output_tokens=settings.llm_max_output_tokens,
                # Retries belong to the workflow, which records each attempt
                max_retries=1,
                base_url=base_url,
            )
            if settings.gemini_api_key
            else None
        )

    async def generate[T: BaseModel](self, prompt: Prompt, schema: type[T]) -> LLMResult[T]:
        if self._chat is None:
            raise LLMNotConfiguredError("GEMINI_API_KEY is not set")
        structured = self._chat.with_structured_output(
            schema, method="json_schema", include_raw=True
        )
        messages = [SystemMessage(prompt.instructions), HumanMessage(prompt.user_message())]
        try:
            async with asyncio.timeout(self._timeout):
                answer: Any = await structured.ainvoke(messages)
        except _RETRYABLE as exc:
            raise LLMUnavailableError(type(exc).__name__) from exc
        except ModelError as exc:
            raise LLMRejectedError(type(exc).__name__) from exc

        raw: AIMessage = answer["raw"]
        usage = raw.usage_metadata
        parsed = answer["parsed"]
        return LLMResult(
            parsed=parsed if isinstance(parsed, schema) else None,
            problem=None if isinstance(parsed, schema) else describe_problem(answer),
            model=self._model_name,
            input_tokens=usage["input_tokens"] if usage else 0,
            output_tokens=usage["output_tokens"] if usage else 0,
        )


def describe_problem(answer: dict[str, Any]) -> str:
    error = answer.get("parsing_error")
    cause = error if isinstance(error, ValidationError) else getattr(error, "__cause__", None)
    if isinstance(cause, ValidationError):
        return describe_validation(cause)
    return NOT_JSON
