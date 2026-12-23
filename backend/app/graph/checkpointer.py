"""LangGraph's saved state, kept in its own PostgreSQL schema."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
from psycopg import AsyncConnection, sql
from psycopg.rows import DictRow, dict_row
from psycopg_pool import AsyncConnectionPool

from app.core.config import Settings

SCHEMA = "langgraph"


@asynccontextmanager
async def open_pool(
    settings: Settings, max_size: int = 5
) -> AsyncIterator[AsyncConnectionPool[AsyncConnection[DictRow]]]:
    """Connections with the options LangGraph requires. Also used for workflow locks."""
    kwargs: dict[str, Any] = {
        "host": settings.postgres_host,
        "port": settings.postgres_port,
        "user": settings.postgres_user,
        "password": settings.postgres_password.get_secret_value(),
        "dbname": settings.postgres_db,
        "connect_timeout": 5,
        "options": f"-c search_path={SCHEMA}",
        "autocommit": True,
        "prepare_threshold": 0,
        "row_factory": dict_row,
    }
    pool: AsyncConnectionPool[AsyncConnection[DictRow]] = AsyncConnectionPool(
        kwargs=kwargs,
        min_size=1,
        max_size=max_size,
        open=False,
        check=AsyncConnectionPool.check_connection,
    )
    async with pool:
        yield pool


def make_checkpointer(
    pool: AsyncConnectionPool[AsyncConnection[DictRow]],
) -> AsyncPostgresSaver:
    # State is plain JSON, so loading Python objects from the database is never needed
    return AsyncPostgresSaver(pool, serde=JsonPlusSerializer(allowed_msgpack_modules=None))


async def set_up_checkpointer(settings: Settings) -> None:
    """Create or upgrade LangGraph's tables. Alembic does not manage them."""
    async with open_pool(settings) as pool:
        async with pool.connection() as connection:
            await connection.execute(
                sql.SQL("CREATE SCHEMA IF NOT EXISTS {}").format(sql.Identifier(SCHEMA))
            )
        await make_checkpointer(pool).setup()
