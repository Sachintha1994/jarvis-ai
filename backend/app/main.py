from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import httpx2
from fastapi import FastAPI

from app.api.router import build_router
from app.api.web import add_screens
from app.core.config import Settings, get_settings
from app.core.errors import register_error_handlers
from app.core.logging import configure_logging, get_logger
from app.core.middleware import RequestContextMiddleware
from app.database.session import Database
from app.integrations.imap.client import Connect, connect_with_tls
from app.integrations.mail import open_mail_http
from app.services.auth import RateLimiter
from app.services.mail_sync import MailSync
from app.services.mailboxes import Mailboxes

logger = get_logger(__name__)


REQUESTS_PER_MINUTE = 120
LOGINS_PER_MINUTE = 5
QUESTIONS_PER_MINUTE = 20


def create_app(
    settings: Settings | None = None,
    mail_transport: httpx2.AsyncBaseTransport | None = None,
    connect_imap: Connect = connect_with_tls,
) -> FastAPI:
    settings = settings or get_settings()
    configure_logging(settings.log_level)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        database = Database(settings)
        logger.info("application_started", environment=settings.app_env)
        try:
            async with open_mail_http(mail_transport) as http:
                mailboxes = Mailboxes(database, settings, http, connect_imap)
                app.state.database = database
                app.state.mailboxes = mailboxes
                app.state.mail_sync = MailSync(database, settings, mailboxes)
                yield
        finally:
            await database.close()
            logger.info("application_stopped")

    app = FastAPI(
        title="Jarvis AI",
        version="0.1.0",
        lifespan=lifespan,
        docs_url=None if settings.is_production else "/docs",
        redoc_url=None,
        openapi_url=None if settings.is_production else "/openapi.json",
    )
    app.state.settings = settings
    app.state.request_limiter = RateLimiter(REQUESTS_PER_MINUTE)
    app.state.login_limiter = RateLimiter(LOGINS_PER_MINUTE)
    app.state.question_limiter = RateLimiter(QUESTIONS_PER_MINUTE)
    app.add_middleware(RequestContextMiddleware)
    register_error_handlers(app)
    app.include_router(build_router())
    add_screens(app)
    return app
