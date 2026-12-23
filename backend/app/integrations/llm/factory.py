from app.core.config import LLMProvider, Settings
from app.core.logging import get_logger
from app.integrations.llm.base import LLMClient
from app.integrations.llm.gemini import GeminiClient
from app.integrations.llm.local import LocalClient
from app.integrations.llm.sample import SampleClient

logger = get_logger(__name__)


def make_llm_client(settings: Settings) -> LLMClient:
    match settings.llm_provider:
        case LLMProvider.SAMPLE:
            logger.warning("sample_llm_in_use")
            return SampleClient()
        case LLMProvider.LOCAL:
            return LocalClient(settings)
        case LLMProvider.GEMINI:
            if settings.gemini_api_key is None:
                logger.warning("gemini_key_missing")
            elif not settings.gemini_paid_tier:
                logger.warning("gemini_unpaid_tier", effect="Real mail is not analysed")
            return GeminiClient(settings)
