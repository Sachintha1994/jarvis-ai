from datetime import date
from http import HTTPStatus

from fastapi import APIRouter

from app.api.dependencies import CurrentUserId, SessionDep
from app.models import Briefing
from app.schemas.briefing import (
    BriefingItem,
    BriefingList,
    BriefingRequested,
    BriefingResponse,
    Delivery,
    DeliveryList,
)
from app.services.briefings import BriefingService
from app.services.delivery import DeliveryService

router = APIRouter(prefix="/briefings", tags=["briefings"])


@router.get("", summary="Daily briefings, the newest first, without their lists")
async def history(session: SessionDep, user_id: CurrentUserId) -> BriefingList:
    found = await BriefingService(session).earlier(user_id)
    return BriefingList(items=[BriefingItem.model_validate(briefing) for briefing in found])


@router.get("/latest", summary="The newest daily briefing, or 404")
async def latest(session: SessionDep, user_id: CurrentUserId) -> BriefingResponse:
    service = BriefingService(session)
    return await _answer(service, await service.latest(user_id))


@router.get("/deliveries", summary="The last emails with the briefing, and how each one went")
async def deliveries(session: SessionDep, user_id: CurrentUserId) -> DeliveryList:
    found = await DeliveryService(session).latest(user_id)
    return DeliveryList(items=[Delivery.model_validate(log) for log in found])


@router.get("/{day}", summary="The briefing of one day, or 404")
async def of_day(day: date, session: SessionDep, user_id: CurrentUserId) -> BriefingResponse:
    service = BriefingService(session)
    return await _answer(service, await service.of(user_id, day))


async def _answer(service: BriefingService, briefing: Briefing) -> BriefingResponse:
    answer = BriefingResponse.model_validate(briefing)
    answer.writing = await service.being_written(briefing)
    return answer


@router.post(
    "/generate", status_code=HTTPStatus.ACCEPTED, summary="Write today's briefing again now"
)
async def generate(session: SessionDep, user_id: CurrentUserId) -> BriefingRequested:
    return BriefingRequested(job_id=await BriefingService(session).request(user_id))
