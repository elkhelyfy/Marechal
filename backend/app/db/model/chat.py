from datetime import datetime
from uuid import UUID

from sqlalchemy import ForeignKey, Index, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, CreatedAt, JsonDict, Pk, TenantId, UpdatedAt
from app.db.enums import ChatRole, chat_role_type


class Chat(Base):
    __tablename__ = "chats"
    __table_args__ = (
        Index("chats_env_coll_time_idx", "env_id", "collection_id", text("updated_at DESC")),
    )

    id: Mapped[Pk]
    org_id: Mapped[TenantId]
    env_id: Mapped[TenantId]
    collection_id: Mapped[UUID] = mapped_column(ForeignKey("collections.id", ondelete="CASCADE"))

    title: Mapped[str]
    created_at: Mapped[CreatedAt]
    updated_at: Mapped[UpdatedAt]
    deleted_at: Mapped[datetime | None]

    messages: Mapped[list[ChatMessage]] = relationship(
        back_populates="chat",
        lazy="raise",
        cascade="all, delete-orphan",
        order_by="ChatMessage.created_at",
    )


class ChatMessage(Base):
    __tablename__ = "chat_messages"
    __table_args__ = (Index("chat_messages_chat_time_idx", "chat_id", "created_at"),)

    id: Mapped[Pk]
    org_id: Mapped[TenantId]
    env_id: Mapped[TenantId]
    chat_id: Mapped[UUID] = mapped_column(ForeignKey("chats.id", ondelete="CASCADE"))

    role: Mapped[ChatRole] = mapped_column(chat_role_type)
    content: Mapped[str]
    refused: Mapped[bool] = mapped_column(server_default=text("false"))
    payload: Mapped[JsonDict]
    created_at: Mapped[CreatedAt]

    chat: Mapped[Chat] = relationship(back_populates="messages", lazy="raise")
