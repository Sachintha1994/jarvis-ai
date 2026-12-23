from fastapi import APIRouter, Depends

from app.api import (
    alerts,
    approvals,
    assistant,
    auth,
    briefings,
    contacts,
    dashboard,
    gmail,
    health,
    jobs,
    mailboxes,
    sender_rules,
    settings,
    tasks,
)
from app.api.dependencies import check_origin, get_current_user_id, limit_requests


def build_router() -> APIRouter:
    router = APIRouter(prefix="/api/v1")
    router.include_router(health.router)

    guarded = APIRouter(dependencies=[Depends(limit_requests), Depends(check_origin)])
    guarded.include_router(auth.router)
    for private in (
        alerts.router,
        approvals.router,
        assistant.router,
        briefings.router,
        contacts.router,
        dashboard.router,
        gmail.router,
        gmail.outlook,
        jobs.router,
        mailboxes.router,
        sender_rules.router,
        settings.router,
        tasks.router,
    ):
        # Set here as well as in each route, so that a new route cannot forget it
        guarded.include_router(private, dependencies=[Depends(get_current_user_id)])
    router.include_router(guarded)
    return router
