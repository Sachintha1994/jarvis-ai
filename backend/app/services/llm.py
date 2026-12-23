import time
import uuid
from dataclasses import replace
from datetime import timedelta

from pydantic import BaseModel

from app.core.errors import DeferJobError, JobError
from app.core.logging import get_logger
from app.database.session import Database
from app.integrations.llm.base import LLMClient, LLMResult, Prompt
from app.repositories.processing_logs import ProcessingLogRepository

logger = get_logger(__name__)

CHECK_AGAIN_SECONDS = 3600


class TokenLimitError(DeferJobError):
    code = "token_limit"


class PaidTierRequiredError(DeferJobError):
    code = "paid_tier_required"


class LLMService:
    """Every model call goes through here, so each one is measured and counted."""

    def __init__(
        self,
        database: Database,
        client: LLMClient,
        *,
        daily_token_limit: int,
        max_content_chars: int,
        allow_real_content: bool,
    ) -> None:
        self._database = database
        self._client = client
        self._daily_token_limit = daily_token_limit
        self._max_content_chars = max_content_chars
        self._allow_real_content = allow_real_content

    async def generate[T: BaseModel](
        self, *, job_id: uuid.UUID, step: str, prompt: Prompt, schema: type[T]
    ) -> LLMResult[T]:
        if not (prompt.made_up or self._allow_real_content):
            raise PaidTierRequiredError(CHECK_AGAIN_SECONDS)
        await self._check_limit()
        prompt = replace(prompt, content=prompt.content[: self._max_content_chars])
        started = time.perf_counter()
        result: LLMResult[T] | None = None
        error_code: str | None = "unexpected"
        try:
            result = await self._client.generate(prompt, schema)
            error_code = None if result.parsed is not None else "invalid_output"
            return result
        except JobError as exc:
            error_code = exc.code
            raise
        finally:
            async with self._database.session() as session:
                ProcessingLogRepository(session).add(
                    job_id=job_id,
                    step=step,
                    outcome="ERROR" if error_code else "OK",
                    duration_ms=round((time.perf_counter() - started) * 1000),
                    model=result.model if result else None,
                    prompt_version=prompt.version,
                    input_tokens=result.input_tokens if result else None,
                    output_tokens=result.output_tokens if result else None,
                    error_code=error_code,
                )
                await session.commit()

    async def _check_limit(self) -> None:
        async with self._database.session() as session:
            used = await ProcessingLogRepository(session).tokens_used(timedelta(days=1))
        if used >= self._daily_token_limit:
            logger.warning("token_limit_reached", used=used, limit=self._daily_token_limit)
            raise TokenLimitError(CHECK_AGAIN_SECONDS)
