import uuid
from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import Depends, Request
from fastapi.security import APIKeyCookie
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import ForbiddenError
from app.database.session import Database
from app.services.auth import AuthService, CurrentSession, RateLimiter
from app.services.health import HealthService
from app.services.mail_sync import MailSync
from app.services.mailboxes import Mailboxes

SESSION_COOKIE = "jarvis_session"
SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


def get_settings(request: Request) -> Settings:
    settings: Settings = request.app.state.settings
    return settings


SettingsDep = Annotated[Settings, Depends(get_settings)]


def get_database(request: Request) -> Database:
    database: Database = request.app.state.database
    return database


DatabaseDep = Annotated[Database, Depends(get_database)]


async def get_session(database: DatabaseDep) -> AsyncIterator[AsyncSession]:
    """One session per request. Services commit; anything uncommitted is rolled back."""
    async with database.session() as session:
        yield session


SessionDep = Annotated[AsyncSession, Depends(get_session)]


def get_health_service(database: DatabaseDep) -> HealthService:
    return HealthService(database.engine)


HealthServiceDep = Annotated[HealthService, Depends(get_health_service)]


def get_client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


ClientIp = Annotated[str, Depends(get_client_ip)]


def limit_requests(request: Request, ip_address: ClientIp) -> None:
    limiter: RateLimiter = request.app.state.request_limiter
    limiter.check(ip_address)


def limit_logins(request: Request, ip_address: ClientIp) -> None:
    limiter: RateLimiter = request.app.state.login_limiter
    limiter.check(ip_address)


def limit_questions(request: Request, ip_address: ClientIp) -> None:
    limiter: RateLimiter = request.app.state.question_limiter
    limiter.check(ip_address)


def check_origin(request: Request, settings: SettingsDep) -> None:
    """Other websites cannot change anything, even while the owner is logged in."""
    if request.method not in SAFE_METHODS and request.headers.get("origin") != settings.app_origin:
        raise ForbiddenError("The Origin header must match APP_ORIGIN")


async def get_current_session(
    session: SessionDep,
    token: Annotated[str | None, Depends(APIKeyCookie(name=SESSION_COOKIE, auto_error=False))],
) -> CurrentSession:
    return await AuthService(session).authenticate(token)


CurrentSessionDep = Annotated[CurrentSession, Depends(get_current_session)]


def get_current_user_id(current: CurrentSessionDep) -> uuid.UUID:
    return current.user_id


CurrentUserId = Annotated[uuid.UUID, Depends(get_current_user_id)]


def get_mailboxes(request: Request) -> Mailboxes:
    mailboxes: Mailboxes = request.app.state.mailboxes
    return mailboxes


def get_mail_sync(request: Request) -> MailSync:
    sync: MailSync = request.app.state.mail_sync
    return sync


MailboxesDep = Annotated[Mailboxes, Depends(get_mailboxes)]
MailSyncDep = Annotated[MailSync, Depends(get_mail_sync)]
