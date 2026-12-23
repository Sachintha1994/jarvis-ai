import time
from http import HTTPStatus

from starlette.datastructures import MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.errors import error_response
from app.core.logging import get_logger
from app.core.request_context import start_request_context

logger = get_logger(__name__)


class RequestContextMiddleware:
    """Gives each request an ID, logs its outcome and turns unexpected errors into a plain 500."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        request_id = start_request_context()
        started = time.perf_counter()
        status: int | None = None

        async def send_with_id(message: Message) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
                MutableHeaders(scope=message)["X-Request-ID"] = request_id
            await send(message)

        try:
            await self.app(scope, receive, send_with_id)
        except Exception:
            logger.exception("request_error")
            if status is not None:
                # The response has started, so the connection can only be dropped
                raise
            response = error_response(
                HTTPStatus.INTERNAL_SERVER_ERROR, "internal_error", "Something went wrong"
            )
            await response(scope, receive, send_with_id)
        finally:
            # The query string is left out because it can hold search terms and OAuth codes
            logger.info(
                "request",
                method=scope["method"],
                path=scope["path"],
                status=status,
                duration_ms=round((time.perf_counter() - started) * 1000, 1),
            )
