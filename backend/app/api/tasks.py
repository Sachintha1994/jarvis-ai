import uuid
from http import HTTPStatus
from typing import Annotated

from fastapi import APIRouter, Query

from app.api.dependencies import CurrentUserId, SessionDep
from app.schemas.task import TaskCreate, TaskList, TaskResponse, TaskUpdate
from app.services.tasks import TaskService, View

router = APIRouter(prefix="/tasks", tags=["tasks"])


@router.get("", summary="Open tasks, the next one due first, or those that are done")
async def list_tasks(
    session: SessionDep,
    user_id: CurrentUserId,
    view: View = View.OPEN,
    limit: Annotated[int, Query(ge=1, le=200)] = 200,
) -> TaskList:
    tasks = await TaskService(session).list(user_id, view, limit)
    return TaskList(items=[TaskResponse.model_validate(task) for task in tasks])


@router.post("", status_code=HTTPStatus.CREATED)
async def create_task(
    body: TaskCreate, session: SessionDep, user_id: CurrentUserId
) -> TaskResponse:
    return TaskResponse.model_validate(
        await TaskService(session).create(user_id, body.model_dump())
    )


@router.patch("/{task_id}")
async def update_task(
    task_id: uuid.UUID, body: TaskUpdate, session: SessionDep, user_id: CurrentUserId
) -> TaskResponse:
    changes = body.model_dump(exclude_unset=True)
    return TaskResponse.model_validate(await TaskService(session).update(task_id, user_id, changes))


@router.delete("/{task_id}", status_code=HTTPStatus.NO_CONTENT)
async def delete_task(task_id: uuid.UUID, session: SessionDep, user_id: CurrentUserId) -> None:
    await TaskService(session).delete(task_id, user_id)
