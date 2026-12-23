"""Alembic environment. The database URL comes from the application settings.

Only the default schema is compared with the models, so LangGraph's own tables
in the `langgraph` schema (Phase 2) are left alone.
"""

import asyncio

from sqlalchemy import Connection
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool

from alembic import context
from app.core.config import Settings, get_settings
from app.core.logging import configure_logging
from app.models import Base

settings: Settings = context.config.attributes.get("settings") or get_settings()


def run_offline() -> None:
    context.configure(
        url=settings.database_url,
        target_metadata=Base.metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()


def run_with_connection(connection: Connection) -> None:
    context.configure(connection=connection, target_metadata=Base.metadata)
    with context.begin_transaction():
        context.run_migrations()


async def run_online() -> None:
    engine = create_async_engine(settings.database_url, poolclass=NullPool, hide_parameters=True)
    try:
        async with engine.connect() as connection:
            await connection.run_sync(run_with_connection)
    finally:
        await engine.dispose()


configure_logging(settings.log_level)
if context.is_offline_mode():
    run_offline()
else:
    # psycopg cannot use the default event loop on Windows
    asyncio.run(run_online(), loop_factory=asyncio.SelectorEventLoop)
