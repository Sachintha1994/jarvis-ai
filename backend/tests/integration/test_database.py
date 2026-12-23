import asyncio
from typing import Any

import httpx
import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from alembic import command
from app.api.dependencies import get_session
from app.core.config import Settings
from app.database.session import Database
from app.models import User
from tests.conftest import alembic_config

pytestmark = pytest.mark.integration


def new_user(email: str = "owner@example.com") -> User:
    return User(email=email, password_hash="not-a-real-hash", display_name="Owner")


async def scalar(database: Database, statement: str) -> Any:
    async with database.engine.connect() as connection:
        return await connection.scalar(text(statement))


async def test_health_is_200_when_the_database_is_up(client: httpx.AsyncClient) -> None:
    response = await client.get("/api/v1/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "database": "ok"}


def test_migrations_run_forward_back_and_forward(empty_database: Settings) -> None:
    config = alembic_config(empty_database)
    command.upgrade(config, "head")
    command.downgrade(config, "base")
    command.upgrade(config, "head")


def test_models_match_migrations(migrated_database: Settings) -> None:
    command.check(alembic_config(migrated_database))


async def _create_langgraph_table(settings: Settings) -> None:
    database = Database(settings)
    async with database.engine.begin() as connection:
        await connection.execute(text("CREATE SCHEMA langgraph"))
        await connection.execute(text("CREATE TABLE langgraph.checkpoints (id int)"))
    await database.close()


def test_langgraph_tables_are_ignored(
    migrated_database: Settings,
) -> None:
    asyncio.run(_create_langgraph_table(migrated_database), loop_factory=asyncio.SelectorEventLoop)
    command.check(alembic_config(migrated_database))


async def _run(settings: Settings, *statements: str) -> list[Any]:
    database = Database(settings)
    async with database.engine.begin() as connection:
        results = [await connection.execute(text(statement)) for statement in statements]
        found = [row.scalar() for row in results if row.returns_rows]
    await database.close()
    return found


WHATSAPP_TABLE = "SELECT to_regclass('whatsapp_messages')::text"


def test_empty_whatsapp_tables_are_dropped(empty_database: Settings) -> None:
    config = alembic_config(empty_database)
    command.upgrade(config, "0007")
    assert asyncio.run(_run(empty_database, WHATSAPP_TABLE)) == ["whatsapp_messages"]
    command.upgrade(config, "head")
    assert asyncio.run(_run(empty_database, WHATSAPP_TABLE)) == [None]


def test_whatsapp_tables_with_data_are_kept(empty_database: Settings) -> None:
    config = alembic_config(empty_database)
    command.upgrade(config, "0007")
    store = "INSERT INTO webhook_events (provider, payload_sha256) VALUES ('WHATSAPP', 'x')"
    asyncio.run(_run(empty_database, store))
    command.upgrade(config, "head")
    count = "SELECT count(*) FROM webhook_events"
    assert asyncio.run(_run(empty_database, WHATSAPP_TABLE, count)) == ["whatsapp_messages", 1]
    command.downgrade(config, "0007")
    command.upgrade(config, "head")
    assert asyncio.run(_run(empty_database, count)) == [1]


async def test_vector_search_works(database: Database) -> None:
    distance = await scalar(database, "SELECT '[1,0]'::vector <=> '[0,1]'::vector")
    assert distance == pytest.approx(1.0)


async def test_user_defaults_are_filled_in(database: Database) -> None:
    async with database.session() as session:
        user = new_user()
        session.add(user)
        await session.commit()
        await session.refresh(user)
    assert user.id is not None
    assert user.timezone == "Asia/Colombo"
    assert user.is_active is True
    assert user.created_at.tzinfo is not None


async def test_email_is_unique_ignoring_case_and_errors_hide_values(database: Database) -> None:
    async with database.session() as session:
        session.add(new_user("owner@example.com"))
        await session.commit()
        session.add(new_user("Owner@Example.com"))
        with pytest.raises(IntegrityError) as error:
            await session.commit()
    assert "not-a-real-hash" not in str(error.value)


async def test_uncommitted_work_is_rolled_back_when_a_request_fails(database: Database) -> None:
    dependency = get_session(database)
    session = await anext(dependency)
    session.add(new_user())
    await session.flush()
    with pytest.raises(RuntimeError):
        await dependency.athrow(RuntimeError("request failed"))  # type: ignore[attr-defined]
    assert await scalar(database, "SELECT count(*) FROM users") == 0
