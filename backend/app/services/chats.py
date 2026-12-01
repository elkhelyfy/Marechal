import logging
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import NotFound
from app.core.scope import Scope
from app.db.enums import ChatRole
from app.db.model.chat import Chat, ChatMessage
from app.db.model.collection import Collection
from app.services import collections as collections_service

logger = logging.getLogger(__name__)

TITLE_MAX_CHARS = 60

UNTITLED = "New chat"


class ChatView:
    __slots__ = ("collection_name", "created_at", "id", "message_count", "title", "updated_at")

    def __init__(self, chat: Chat, collection_name: str, message_count: int = 0):
        self.id = chat.id
        self.title = chat.title
        self.collection_name = collection_name
        self.created_at = chat.created_at
        self.updated_at = chat.updated_at
        self.message_count = message_count


def title_from(question: str) -> str:
    cleaned = " ".join(question.split())
    if not cleaned:
        return UNTITLED
    if len(cleaned) <= TITLE_MAX_CHARS:
        return cleaned
    return cleaned[: TITLE_MAX_CHARS - 1].rstrip() + "…"


async def list_chats(
    session: AsyncSession, scope: Scope, *, collection_name: str | None = None
) -> list[ChatView]:
    query = (
        select(Chat, Collection.name, func.count(ChatMessage.id))
        .join(Collection, Collection.id == Chat.collection_id)
        .outerjoin(ChatMessage, ChatMessage.chat_id == Chat.id)
        .where(Chat.env_id == scope.env_id, Chat.deleted_at.is_(None))
        .group_by(Chat.id, Collection.name)
        .order_by(Chat.updated_at.desc())
    )
    if collection_name is not None:
        query = query.where(Collection.name == collection_name)

    rows = (await session.execute(query)).all()
    return [ChatView(c, name, count) for c, name, count in (row._tuple() for row in rows)]


async def create_chat(
    session: AsyncSession, scope: Scope, *, collection_name: str, title: str | None = None
) -> ChatView:
    collection_id = await collections_service.resolve_collection_id(
        session, scope, name=collection_name
    )
    chat = Chat(
        org_id=scope.org_id,
        env_id=scope.env_id,
        collection_id=collection_id,
        title=title or UNTITLED,
    )
    session.add(chat)
    await session.flush()
    return ChatView(chat, collection_name)


async def get_chat(
    session: AsyncSession, scope: Scope, *, chat_id: UUID
) -> tuple[ChatView, list[ChatMessage]]:
    chat, collection_name = await _load(session, scope, chat_id=chat_id)
    messages = list(
        (
            await session.scalars(
                select(ChatMessage)
                .where(ChatMessage.chat_id == chat.id, ChatMessage.env_id == scope.env_id)
                .order_by(ChatMessage.created_at, ChatMessage.id)
            )
        ).all()
    )
    return ChatView(chat, collection_name, len(messages)), messages


async def append_message(
    session: AsyncSession,
    scope: Scope,
    *,
    chat_id: UUID,
    role: ChatRole,
    content: str,
    refused: bool = False,
    payload: dict[str, Any] | None = None,
) -> ChatMessage:
    chat, _ = await _load(session, scope, chat_id=chat_id)

    message = ChatMessage(
        org_id=scope.org_id,
        env_id=scope.env_id,
        chat_id=chat.id,
        role=role,
        content=content,
        refused=refused,
        payload=payload or {},
    )
    session.add(message)

    values: dict[str, Any] = {"updated_at": datetime.now(UTC)}
    if role is ChatRole.user and chat.title == UNTITLED:
        values["title"] = title_from(content)

    await session.execute(update(Chat).where(Chat.id == chat.id).values(**values))
    await session.flush()
    return message


async def delete_chat(session: AsyncSession, scope: Scope, *, chat_id: UUID) -> None:
    await _load(session, scope, chat_id=chat_id)
    await session.execute(
        update(Chat)
        .where(Chat.id == chat_id, Chat.env_id == scope.env_id)
        .values(deleted_at=datetime.now(UTC))
    )


async def _load(session: AsyncSession, scope: Scope, *, chat_id: UUID) -> tuple[Chat, str]:
    row = (
        await session.execute(
            select(Chat, Collection.name)
            .join(Collection, Collection.id == Chat.collection_id)
            .where(Chat.id == chat_id, Chat.env_id == scope.env_id, Chat.deleted_at.is_(None))
        )
    ).first()
    if row is None:
        raise NotFound(f"chat '{chat_id}' does not exist", code="chat_not_found")
    chat, collection_name = row._tuple()
    return chat, collection_name
