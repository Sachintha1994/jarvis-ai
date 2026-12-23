from typing import Any

from pydantic import BaseModel

from app.integrations.llm.base import LLMResult, Prompt
from app.models import SAMPLE_MODEL


class SampleClient:
    """Canned answers for trying the engine locally without a key. Not a language model."""

    async def generate[T: BaseModel](self, prompt: Prompt, schema: type[T]) -> LLMResult[T]:
        urgent = "today" in prompt.content.lower()
        priority = "URGENT" if urgent else "NORMAL"
        answers: dict[str, dict[str, Any]] = {
            "MessageCheck": {
                "urgency": "URGENT" if urgent else "ROUTINE",
                "reason": "Canned answer from the sample client",
                "follow_up": "Reply before the end of the day" if urgent else None,
            },
            "EmailAnalysis": {
                "priority": priority,
                "summary": "Canned answer from the sample client",
                "requires_reply": urgent,
                "action_items": ["Reply before the end of the day"] if urgent else [],
            },
            "AssistantAnswer": {
                "reply": "The AI model is switched off, so I cannot answer yet.",
            },
            "ReplyDraftAnswer": {"language": "English", "reply": "Canned answer"},
            "BriefingWording": {"overview": "Canned answer from the sample client", "top": []},
        }
        return LLMResult(
            parsed=schema.model_validate(answers[schema.__name__]),
            problem=None,
            model=SAMPLE_MODEL,
            input_tokens=0,
            output_tokens=0,
        )
