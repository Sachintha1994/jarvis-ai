import asyncio

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from app.core.logging import get_logger

logger = get_logger(__name__)


class HealthService:
    def __init__(self, engine: AsyncEngine, timeout_seconds: float = 3) -> None:
        self._engine = engine
        self._timeout_seconds = timeout_seconds

    async def database_is_reachable(self) -> bool:
        try:
            async with asyncio.timeout(self._timeout_seconds), self._engine.connect() as connection:
                await connection.execute(text("SELECT 1"))
        except Exception as exc:
            # Any failure here means "not reachable". The type is enough to diagnose it,
            # and the message can include connection details.
            logger.warning("database_unreachable", error_type=type(exc).__name__)
            return False
        return True
