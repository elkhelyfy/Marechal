from typing import TYPE_CHECKING, Any
from uuid import UUID

from sqlalchemy import ForeignKey, Index, UniqueConstraint
from sqlalchemy import text as sa_text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, CreatedAt, JsonDict, Pk, TenantId
from app.db.enums import ChunkType, chunk_type_type

if TYPE_CHECKING:
    from app.db.model.document import Document


class Chunk(Base):
    __tablename__ = "chunks"
    __table_args__ = (
        UniqueConstraint("document_id", "chunk_index"),
        Index("chunks_env_coll_idx", "env_id", "collection_id"),
    )

    id: Mapped[Pk]
    org_id: Mapped[TenantId]
    env_id: Mapped[TenantId]
    collection_id: Mapped[TenantId]
    document_id: Mapped[UUID] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"))

    chunk_index: Mapped[int]
    chunk_type: Mapped[ChunkType] = mapped_column(chunk_type_type, server_default=sa_text("'text'"))
    text: Mapped[str]
    contextual_header: Mapped[str | None]

    page_number: Mapped[int | None]
    bbox: Mapped[dict[str, Any] | None] = mapped_column(JSONB)

    figure_key: Mapped[str | None]
    token_count: Mapped[int | None]
    custom_metadata: Mapped[JsonDict]
    created_at: Mapped[CreatedAt]

    document: Mapped[Document] = relationship(back_populates="chunks", lazy="raise")


class ChunkRelation(Base):
    __tablename__ = "chunk_relations"

    from_chunk_id: Mapped[UUID] = mapped_column(
        ForeignKey("chunks.id", ondelete="CASCADE"), primary_key=True
    )
    to_chunk_id: Mapped[UUID] = mapped_column(
        ForeignKey("chunks.id", ondelete="CASCADE"), primary_key=True
    )
    org_id: Mapped[TenantId]
    env_id: Mapped[TenantId]
    relation_type: Mapped[str] = mapped_column(primary_key=True)
    created_at: Mapped[CreatedAt]
