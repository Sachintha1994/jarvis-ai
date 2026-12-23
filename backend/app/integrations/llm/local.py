import json
from typing import Any

import httpx2
from pydantic import BaseModel, ValidationError

from app.core.config import Settings
from app.integrations.llm.base import (
    NOT_JSON,
    LLMRejectedError,
    LLMResult,
    LLMStartingError,
    LLMUnavailableError,
    Prompt,
    describe_validation,
)

CHECK_AGAIN_SECONDS = 30
# At about 5 tokens a second, a model that rambles would block the others for many minutes
MAX_OUTPUT_TOKENS = 1500


class LocalClient:
    """A model served by llama.cpp on the owner's own server."""

    def __init__(
        self, settings: Settings, transport: httpx2.AsyncBaseTransport | None = None
    ) -> None:
        self._transport = transport
        self._url = f"{settings.local_llm_url.rstrip('/')}/v1/chat/completions"
        self._timeout = settings.llm_timeout_seconds
        self._max_output_tokens = min(settings.llm_max_output_tokens, MAX_OUTPUT_TOKENS)

    async def generate[T: BaseModel](self, prompt: Prompt, schema: type[T]) -> LLMResult[T]:
        shape = schema.model_json_schema()
        # Small models skip optional fields, so ask for each one. It can still be null.
        shape["required"] = list(shape["properties"])
        body = {
            "messages": [
                {"role": "system", "content": prompt.instructions},
                {"role": "user", "content": prompt.user_message()},
            ],
            "response_format": {
                "type": "json_schema",
                "json_schema": {"name": schema.__name__, "schema": shape},
            },
            "temperature": 0,
            "max_tokens": self._max_output_tokens,
            # Thinking aloud first would take several times longer
            "chat_template_kwargs": {"enable_thinking": False},
        }
        try:
            # Never through a proxy: this server is on the same machine or network
            async with httpx2.AsyncClient(
                timeout=self._timeout, trust_env=False, transport=self._transport
            ) as http:
                response = await http.post(self._url, json=body)
        except httpx2.ConnectError as exc:
            raise LLMStartingError(CHECK_AGAIN_SECONDS, type(exc).__name__) from exc
        except httpx2.TransportError as exc:
            raise LLMUnavailableError(type(exc).__name__) from exc
        if response.status_code == 503:
            raise LLMStartingError(CHECK_AGAIN_SECONDS, "loading")
        if response.status_code == 429 or response.is_server_error:
            raise LLMUnavailableError(str(response.status_code))
        if not response.is_success:
            raise LLMRejectedError(str(response.status_code))
        answer: dict[str, Any] = response.json()
        parsed, problem = _parse(answer["choices"][0]["message"].get("content") or "", schema)
        usage = answer.get("usage", {})
        return LLMResult(
            parsed=parsed,
            problem=problem,
            model=str(answer.get("model", "local")),
            input_tokens=usage.get("prompt_tokens", 0),
            output_tokens=usage.get("completion_tokens", 0),
        )


def _parse[T: BaseModel](text: str, schema: type[T]) -> tuple[T | None, str | None]:
    try:
        return schema.model_validate(json.loads(text)), None
    except ValidationError as exc:
        return None, describe_validation(exc)
    except ValueError:
        return None, NOT_JSON
