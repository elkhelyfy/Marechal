from uuid import UUID

from fastapi import APIRouter, status

from app.api.deps import EnvScopeDep, Requires, SessionDep
from app.api.mapping import chat_detail_response, chat_message_response, chat_response
from app.core.permissions import Permission
from app.schemas.chat import (
    AppendMessageRequest,
    ChatDetailResponse,
    ChatListResponse,
    ChatMessageResponse,
    ChatResponse,
    CreateChatRequest,
)
from app.services import chats as chats_service

router = APIRouter(prefix="/chats", tags=["chats"])


@router.get("", response_model=ChatListResponse, dependencies=[Requires(Permission.query_execute)])
async def list_chats(
    session: SessionDep, scope: EnvScopeDep, collection: str | None = None
) -> ChatListResponse:
    views = await chats_service.list_chats(session, scope, collection_name=collection)
    return ChatListResponse(chats=[chat_response(v) for v in views])


@router.post(
    "",
    response_model=ChatResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Requires(Permission.query_execute)],
)
async def create_chat(
    payload: CreateChatRequest, session: SessionDep, scope: EnvScopeDep
) -> ChatResponse:
    view = await chats_service.create_chat(
        session, scope, collection_name=payload.collection, title=payload.title
    )
    return chat_response(view)


@router.get(
    "/{chat_id}",
    response_model=ChatDetailResponse,
    dependencies=[Requires(Permission.query_execute)],
)
async def get_chat(chat_id: UUID, session: SessionDep, scope: EnvScopeDep) -> ChatDetailResponse:
    view, messages = await chats_service.get_chat(session, scope, chat_id=chat_id)
    return chat_detail_response(view, messages)


@router.post(
    "/{chat_id}/messages",
    response_model=ChatMessageResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Requires(Permission.query_execute)],
)
async def append_message(
    chat_id: UUID,
    payload: AppendMessageRequest,
    session: SessionDep,
    scope: EnvScopeDep,
) -> ChatMessageResponse:
    message = await chats_service.append_message(
        session,
        scope,
        chat_id=chat_id,
        role=payload.role,
        content=payload.content,
        refused=payload.refused,
        payload=payload.payload,
    )
    return chat_message_response(message)


@router.delete(
    "/{chat_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Requires(Permission.query_execute)],
)
async def delete_chat(chat_id: UUID, session: SessionDep, scope: EnvScopeDep) -> None:
    await chats_service.delete_chat(session, scope, chat_id=chat_id)
