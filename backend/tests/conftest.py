"""Fixtures. Integration tests use the PostgreSQL server from the POSTGRES_* settings,
and create and drop their own databases on it, so development data is never touched."""

import secrets
import uuid
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import psycopg
import pytest
from alembic.config import Config
from fastapi import FastAPI
from psycopg import sql

from alembic import command
from app.api.dependencies import SESSION_COOKIE
from app.core.config import Environment, Settings
from app.database.session import Database
from app.main import create_app
from app.models import User, UserSession
from app.services.auth import hash_token

ORIGIN = "http://localhost:8000"
BACKEND = Path(__file__).parent.parent


@pytest.fixture
def unreachable_settings() -> Settings:
    """Settings for tests that must not need a database. Nothing listens on port 1."""
    return Settings(
        _env_file=None,
        app_env=Environment.TEST,
        postgres_host="127.0.0.1",
        postgres_port=1,
        postgres_password="not-a-real-password",
    )


@asynccontextmanager
async def running_client(app: FastAPI) -> AsyncIterator[httpx.AsyncClient]:
    transport = httpx.ASGITransport(app=app)
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(transport=transport, base_url="http://test") as client,
    ):
        yield client


def alembic_config(settings: Settings) -> Config:
    config = Config(BACKEND / "alembic.ini")
    config.attributes["settings"] = settings
    return config


@pytest.fixture
def empty_database() -> Iterator[Settings]:
    server = Settings()
    name = f"jarvis_test_{uuid.uuid4().hex[:12]}"
    connect = {
        "host": server.postgres_host,
        "port": server.postgres_port,
        "user": server.postgres_user,
        "password": server.postgres_password.get_secret_value(),
        "dbname": server.postgres_db,
        "connect_timeout": 5,
    }
    with psycopg.connect(**connect, autocommit=True) as admin:  # type: ignore[arg-type]
        admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
        try:
            yield server.model_copy(update={"postgres_db": name, "app_env": Environment.TEST})
        finally:
            admin.execute(sql.SQL("DROP DATABASE {} WITH (FORCE)").format(sql.Identifier(name)))


@pytest.fixture
def migrated_database(empty_database: Settings) -> Settings:
    command.upgrade(alembic_config(empty_database), "head")
    return empty_database


@pytest.fixture
async def database(migrated_database: Settings) -> AsyncIterator[Database]:
    database = Database(migrated_database)
    yield database
    await database.close()


@pytest.fixture
async def owner_id(database: Database) -> uuid.UUID:
    async with database.session() as session:
        owner = User(
            email="owner@example.com",
            password_hash="!",
            display_name="Owner",
            # Otherwise the worker's jobs depend on the time of day the tests run
            briefing_enabled=False,
            # Otherwise each email that needs a reply asks the scripted model twice
            draft_replies=False,
        )
        session.add(owner)
        await session.commit()
        return owner.id


async def log_in_directly(database: Database, user_id: uuid.UUID) -> dict[str, str]:
    """Headers of a logged-in browser. Skips the slow password hash."""
    token = secrets.token_urlsafe(32)
    async with database.session() as session:
        session.add(
            UserSession(
                user_id=user_id,
                token_hash=hash_token(token),
                expires_at=datetime.now(UTC) + timedelta(hours=1),
            )
        )
        await session.commit()
    return {"Cookie": f"{SESSION_COOKIE}={token}", "Origin": ORIGIN}


@pytest.fixture
async def client(
    migrated_database: Settings, database: Database, owner_id: uuid.UUID
) -> AsyncIterator[httpx.AsyncClient]:
    """Logged in as the owner."""
    headers = await log_in_directly(database, owner_id)
    async with running_client(create_app(migrated_database)) as client:
        client.headers.update(headers)
        yield client
