import uuid
from http import HTTPStatus

from fastapi import APIRouter, Depends

from app.api.dependencies import CurrentUserId, SessionDep, limit_questions
from app.schemas.assistant import (
    ChatAccepted,
    ChatList,
    ChatSummary,
    MemoryCreate,
    MemoryList,
    MemoryResponse,
    MessageList,
    MessageResponse,
    Question,
)
from app.services.assistant import AssistantService

router = APIRouter(tags=["assistant"])


@router.post(
    "/assistant/chat",
    status_code=HTTPStatus.ACCEPTED,
    dependencies=[Depends(limit_questions)],
    summary="Ask something. The answer appears in the conversation.",
)
async def ask(body: Question, session: SessionDep, user_id: CurrentUserId) -> ChatAccepted:
    chat_id = await AssistantService(session).ask(user_id, body.message, body.chat_id)
    return ChatAccepted(chat_id=chat_id)


@router.get("/assistant/history", summary="The same as /assistant/chats")
@router.get("/assistant/chats", summary="Conversations, the latest first")
async def list_chats(session: SessionDep, user_id: CurrentUserId) -> ChatList:
    chats = await AssistantService(session).chats(user_id)
    return ChatList(items=[ChatSummary.model_validate(chat) for chat in chats])


@router.get("/assistant/chats/{chat_id}", summary="The last 100 messages, oldest first")
async def list_messages(
    chat_id: uuid.UUID, session: SessionDep, user_id: CurrentUserId
) -> MessageList:
    rows = await AssistantService(session).messages(chat_id, user_id)
    return MessageList(items=[MessageResponse.from_row(row) for row in rows])


@router.get("/memory")
async def list_memories(session: SessionDep, user_id: CurrentUserId) -> MemoryList:
    memories = await AssistantService(session).memories(user_id)
    return MemoryList(items=[MemoryResponse.model_validate(memory) for memory in memories])


@router.post("/memory", status_code=HTTPStatus.CREATED)
async def add_memory(
    body: MemoryCreate, session: SessionDep, user_id: CurrentUserId
) -> MemoryResponse:
    return MemoryResponse.model_validate(
        await AssistantService(session).remember(user_id, body.content)
    )


@router.patch("/memory/{memory_id}")
async def change_memory(
    memory_id: uuid.UUID, body: MemoryCreate, session: SessionDep, user_id: CurrentUserId
) -> MemoryResponse:
    return MemoryResponse.model_validate(
        await AssistantService(session).correct(memory_id, user_id, body.content)
    )


@router.delete("/memory/{memory_id}", status_code=HTTPStatus.NO_CONTENT)
async def delete_memory(memory_id: uuid.UUID, session: SessionDep, user_id: CurrentUserId) -> None:
    await AssistantService(session).forget(memory_id, user_id)
