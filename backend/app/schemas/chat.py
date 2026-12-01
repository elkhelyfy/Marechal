from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field, field_validator

from app.db.enums import ChatRole
from app.schemas.collection import COLLECTION_NAME_PATTERN


class CreateChatRequest(BaseModel):
    collection: str = Field(pattern=COLLECTION_NAME_PATTERN)
    title: str | None = Field(default=None, max_length=200)


class ChatMessageResponse(BaseModel):
    id: UUID
    role: ChatRole
    content: str
    refused: bool
    payload: dict[str, Any]
    created_at: datetime


class ChatResponse(BaseModel):
    id: UUID
    title: str
    collection: str
    message_count: int
    created_at: datetime
    updated_at: datetime


class ChatDetailResponse(ChatResponse):
    messages: list[ChatMessageResponse]


class ChatListResponse(BaseModel):
    chats: list[ChatResponse]


class AppendMessageRequest(BaseModel):
    role: ChatRole
    content: str
    refused: bool = False
    payload: dict[str, Any] = Field(default_factory=dict)

    @field_validator("content")
    @classmethod
    def _not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("content must not be blank")
        return value
