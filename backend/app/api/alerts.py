from fastapi import APIRouter

from app.api.dependencies import CurrentUserId, SessionDep
from app.schemas.alert import AlertList, AlertResponse
from app.services.alerts import AlertService

router = APIRouter(prefix="/alerts", tags=["alerts"])


@router.post("/take", summary="What to show as a notification now. Each is given out once.")
async def take_alerts(session: SessionDep, user_id: CurrentUserId) -> AlertList:
    due = await AlertService(session).take(user_id)
    return AlertList(items=[AlertResponse.from_due(item) for item in due])
