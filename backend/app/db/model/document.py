from datetime import datetime
from typing import TYPE_CHECKING
from uuid import UUID

from sqlalchemy import BigInteger, ForeignKey, Index, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, CreatedAt, JsonDict, Pk, TenantId
from app.db.enums import (
    DocumentSource,
    DocumentStatus,
    ProcessingType,
    document_source_type,
    document_status_type,
    processing_type_type,
)

if TYPE_CHECKING:
    from app.db.model.chunk import Chunk
    from app.db.model.collection import Collection


class Document(Base):
    __tablename__ = "documents"
    __table_args__ = (
        Index(
            "documents_dedupe_uq",
            "collection_id",
            "content_hash",
            unique=True,
            postgresql_where=text("deleted_at IS NULL"),
        ),
        Index("documents_env_coll_idx", "env_id", "collection_id"),
        Index(
            "documents_status_idx",
            "status",
            postgresql_where=text("status NOT IN ('done', 'failed')"),
        ),
    )

    id: Mapped[Pk]
    org_id: Mapped[TenantId]
    env_id: Mapped[TenantId]
    collection_id: Mapped[UUID] = mapped_column(ForeignKey("collections.id", ondelete="CASCADE"))

    filename: Mapped[str]
    mime_type: Mapped[str]
    size_bytes: Mapped[int | None] = mapped_column(BigInteger)
    storage_key: Mapped[str]
    content_hash: Mapped[str]

    source: Mapped[DocumentSource] = mapped_column(document_source_type)
    processing_type: Mapped[ProcessingType] = mapped_column(processing_type_type)

    status: Mapped[DocumentStatus] = mapped_column(
        document_status_type, server_default=text("'pending'")
    )
    error_reason: Mapped[str | None]
    page_count: Mapped[int | None]
    custom_metadata: Mapped[JsonDict]

    created_at: Mapped[CreatedAt]
    indexed_at: Mapped[datetime | None]
    deleted_at: Mapped[datetime | None]

    collection: Mapped[Collection] = relationship(back_populates="documents", lazy="raise")
    chunks: Mapped[list[Chunk]] = relationship(
        back_populates="document", lazy="raise", passive_deletes=True
    )
