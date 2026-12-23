import uuid
from collections.abc import AsyncIterator

import httpx
import pytest
from sqlalchemy import select, text

from app.core.config import Settings
from app.core.errors import ConflictError
from app.database.session import Database
from app.main import create_app
from app.models import AuditLog, User, UserSession
from app.services.auth import AuthService
from tests.conftest import ORIGIN, running_client

pytestmark = pytest.mark.integration

EMAIL, PASSWORD = "owner@example.com", "a long test password"


@pytest.fixture
async def browser(
    migrated_database: Settings, database: Database
) -> AsyncIterator[httpx.AsyncClient]:
    """Not logged in. The account exists."""
    async with database.session() as session:
        await AuthService(session).create_owner(EMAIL, PASSWORD)
    async with running_client(create_app(migrated_database)) as client:
        client.headers["Origin"] = ORIGIN
        yield client


async def log_in(browser: httpx.AsyncClient, email: str = EMAIL, password: str = PASSWORD) -> int:
    body = {"email": email, "password": password}
    return (await browser.post("/api/v1/auth/login", json=body)).status_code


async def test_login_and_logout(browser: httpx.AsyncClient, database: Database) -> None:
    assert (await browser.get("/api/v1/auth/me")).status_code == 401
    assert await log_in(browser, email="Owner@Example.com") == 204
    assert (await browser.get("/api/v1/auth/me")).json()["email"] == EMAIL
    token = browser.cookies["jarvis_session"]
    async with database.session() as session:
        stored = (await session.scalars(select(UserSession))).one()
        user = (await session.scalars(select(User))).one()
    assert token.encode() not in stored.token_hash
    assert user.password_hash.startswith("$argon2id$")

    assert (await browser.post("/api/v1/auth/logout")).status_code == 204
    browser.cookies.set("jarvis_session", token)
    assert (await browser.get("/api/v1/auth/me")).status_code == 401


async def test_the_cookie_is_protected(browser: httpx.AsyncClient) -> None:
    body = {"email": EMAIL, "password": PASSWORD}
    cookie = (await browser.post("/api/v1/auth/login", json=body)).headers["set-cookie"].lower()
    assert "httponly" in cookie
    assert "samesite=lax" in cookie


async def test_wrong_details_look_the_same_and_are_recorded(
    browser: httpx.AsyncClient, database: Database
) -> None:
    answers = []
    for body in (
        {"email": EMAIL, "password": "wrong"},
        {"email": "other@example.com", "password": PASSWORD},
    ):
        response = await browser.post("/api/v1/auth/login", json=body)
        answers.append((response.status_code, response.json()["detail"]))
    assert answers[0] == answers[1] == (401, "Wrong email or password")
    async with database.session() as session:
        assert (await session.scalars(select(AuditLog.action))).all() == ["login.failed"]


async def test_guessing_is_slowed_down(browser: httpx.AsyncClient) -> None:
    assert [await log_in(browser, password="wrong") for _ in range(5)] == [401] * 5
    response = await browser.post("/api/v1/auth/login", json={"email": EMAIL, "password": PASSWORD})
    assert response.status_code == 429
    assert int(response.headers["retry-after"]) > 0


async def test_other_websites_cannot_make_changes(browser: httpx.AsyncClient) -> None:
    await log_in(browser)
    for origin in ("https://evil.example", "null", f"{ORIGIN}.evil.example"):
        response = await browser.post("/api/v1/gmail/sync", headers={"Origin": origin})
        assert response.status_code == 403
    del browser.headers["Origin"]
    assert (await browser.post("/api/v1/gmail/sync")).status_code == 403


async def test_expired_sessions_stop_working(
    browser: httpx.AsyncClient, database: Database
) -> None:
    await log_in(browser)
    async with database.session() as session:
        await session.execute(text("UPDATE user_sessions SET expires_at = now()"))
        await session.commit()
    assert (await browser.get("/api/v1/auth/me")).status_code == 401


async def test_there_is_one_account_and_a_new_password_logs_out(
    browser: httpx.AsyncClient, database: Database
) -> None:
    await log_in(browser)
    async with database.session() as session:
        with pytest.raises(ConflictError):
            await AuthService(session).create_owner("second@example.com", PASSWORD)
        await AuthService(session).change_password("another long password")
    assert (await browser.get("/api/v1/auth/me")).status_code == 401
    assert await log_in(browser) == 401
    assert await log_in(browser, password="another long password") == 204


async def test_the_phase_2_placeholder_becomes_the_owner(
    database: Database, owner_id: uuid.UUID
) -> None:
    async with database.session() as session:
        await AuthService(session).create_owner("me@example.com", PASSWORD)
        assert (await session.scalars(select(User.id))).all() == [owner_id]
