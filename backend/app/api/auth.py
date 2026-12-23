from http import HTTPStatus

from fastapi import APIRouter, Depends, Response

from app.api.dependencies import (
    SESSION_COOKIE,
    ClientIp,
    CurrentSessionDep,
    SessionDep,
    SettingsDep,
    limit_logins,
)
from app.schemas.auth import LoginRequest, UserResponse
from app.services.auth import SESSION_LIFETIME, AuthService

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/login", status_code=HTTPStatus.NO_CONTENT, dependencies=[Depends(limit_logins)])
async def log_in(
    body: LoginRequest,
    response: Response,
    session: SessionDep,
    settings: SettingsDep,
    ip_address: ClientIp,
) -> None:
    token = await AuthService(session).log_in(
        body.email, body.password.get_secret_value(), ip_address
    )
    response.set_cookie(
        SESSION_COOKIE,
        token,
        max_age=int(SESSION_LIFETIME.total_seconds()),
        httponly=True,
        samesite="lax",
        secure=settings.is_production,
    )


@router.post("/logout", status_code=HTTPStatus.NO_CONTENT)
async def log_out(response: Response, session: SessionDep, current: CurrentSessionDep) -> None:
    await AuthService(session).log_out(current)
    response.delete_cookie(SESSION_COOKIE)


@router.get("/me")
async def get_me(session: SessionDep, current: CurrentSessionDep) -> UserResponse:
    return UserResponse.model_validate(await AuthService(session).get_user(current.user_id))
