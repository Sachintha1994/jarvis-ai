"""Application errors and the single error shape returned by the API."""

from http import HTTPStatus

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException

from app.core.request_context import current_request_id
from app.schemas.error import ErrorResponse


class AppError(Exception):
    """Base for expected failures. `detail` is shown to the caller."""

    status = HTTPStatus.BAD_REQUEST
    code = "bad_request"

    def __init__(self, detail: str) -> None:
        super().__init__(detail)
        self.detail = detail
        self.headers: dict[str, str] | None = None


class NotFoundError(AppError):
    status = HTTPStatus.NOT_FOUND
    code = "not_found"


class ConflictError(AppError):
    status = HTTPStatus.CONFLICT
    code = "conflict"


class UnauthorizedError(AppError):
    status = HTTPStatus.UNAUTHORIZED
    code = "unauthorized"


class ForbiddenError(AppError):
    status = HTTPStatus.FORBIDDEN
    code = "forbidden"


class TooManyRequestsError(AppError):
    status = HTTPStatus.TOO_MANY_REQUESTS
    code = "too_many_requests"

    def __init__(self, detail: str, retry_after_seconds: int) -> None:
        super().__init__(detail)
        self.headers = {"Retry-After": str(retry_after_seconds)}


class ServiceUnavailableError(AppError):
    status = HTTPStatus.SERVICE_UNAVAILABLE
    code = "service_unavailable"


class JobError(Exception):
    """A failure inside background work. `code` is stored and shown; the message is not."""

    code = "job_error"


class PermanentJobError(JobError):
    """Trying again would fail the same way."""

    code = "permanent_error"


class DeferJobError(JobError):
    """Not a failure: the job should run later, without using up an attempt."""

    code = "deferred"

    def __init__(self, delay_seconds: float, message: str = "") -> None:
        super().__init__(message)
        self.delay_seconds = delay_seconds


def error_response(
    status: int,
    code: str,
    detail: str,
    title: str | None = None,
    headers: dict[str, str] | None = None,
) -> JSONResponse:
    body = ErrorResponse(
        title=title or HTTPStatus(status).phrase,
        status=status,
        code=code,
        detail=detail,
        request_id=current_request_id(),
    )
    return JSONResponse(
        body.model_dump(),
        status_code=status,
        media_type="application/problem+json",
        headers=headers,
    )


async def _handle_app_error(_: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, AppError)  # noqa: S101
    return error_response(exc.status, exc.code, exc.detail, headers=exc.headers)


async def _handle_http_error(_: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, HTTPException)  # noqa: S101
    code = HTTPStatus(exc.status_code).name.lower()
    headers = dict(exc.headers) if exc.headers else None
    return error_response(exc.status_code, code, str(exc.detail), headers=headers)


async def _handle_validation_error(_: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, RequestValidationError)  # noqa: S101
    # Names the field and the problem, never the value that was sent
    problems = [
        # A validator of ours already says it in full
        error["msg"].removeprefix("Value error, ")
        if error["type"] == "value_error"
        else f"{'.'.join(str(part) for part in error['loc'])}: {error['msg']}"
        for error in exc.errors()
    ]
    return error_response(
        HTTPStatus.UNPROCESSABLE_ENTITY,
        "validation_error",
        "; ".join(problems),
        title="Validation failed",
    )


def register_error_handlers(app: FastAPI) -> None:
    """Unexpected errors are handled by RequestContextMiddleware, which sees all of them."""
    app.add_exception_handler(AppError, _handle_app_error)
    app.add_exception_handler(HTTPException, _handle_http_error)
    app.add_exception_handler(RequestValidationError, _handle_validation_error)
