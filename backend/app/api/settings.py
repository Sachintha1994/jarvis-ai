from fastapi import APIRouter

from app.api.dependencies import CurrentUserId, SessionDep, SettingsDep
from app.models import User
from app.schemas.mailbox import MailboxResponse, MailboxState
from app.schemas.settings import (
    IntegrationsResponse,
    ModelStatus,
    PreferencesResponse,
    PreferencesUpdate,
)
from app.services.auth import AuthService
from app.services.integrations import IntegrationService
from app.services.preferences import PreferenceService

router = APIRouter(tags=["settings"])


@router.get("/integrations")
async def integrations(
    session: SessionDep, user_id: CurrentUserId, settings: SettingsDep
) -> IntegrationsResponse:
    found = await IntegrationService(session).status(user_id)
    call = found.last_model_call
    return IntegrationsResponse(
        mailboxes=[
            MailboxState(
                **MailboxResponse.from_account(account).model_dump(), last_error=last_error
            )
            for account, last_error in found.mailboxes
        ],
        main_address=settings.gmail_address,
        google_redirect_uri=settings.google_redirect_uri,
        outlook_redirect_uri=settings.outlook_redirect_uri,
        model=ModelStatus(
            provider=settings.llm_provider,
            last_used_at=call and call.created_at,
            last_model=call and call.model,
            last_error=call and call.error_code,
        ),
    )


@router.get("/preferences")
async def get_preferences(
    session: SessionDep, user_id: CurrentUserId, settings: SettingsDep
) -> PreferencesResponse:
    owner = await AuthService(session).get_user(user_id)
    may_send = await PreferenceService(session, settings.gmail_address).may_send(user_id)
    return _preferences(owner, may_send=may_send)


@router.patch("/preferences")
async def update_preferences(
    body: PreferencesUpdate, session: SessionDep, user_id: CurrentUserId, settings: SettingsDep
) -> PreferencesResponse:
    service = PreferenceService(session, settings.gmail_address)
    owner = await service.update(user_id, body.model_dump(exclude_unset=True))
    return _preferences(owner, may_send=await service.may_send(user_id))


def _preferences(owner: User, *, may_send: bool) -> PreferencesResponse:
    return PreferencesResponse(
        briefing_enabled=owner.briefing_enabled,
        briefing_time=owner.briefing_time,
        briefing_email=owner.briefing_email,
        may_send=may_send,
        draft_replies=owner.draft_replies,
        keep_mail_days=owner.keep_mail_days,
    )
