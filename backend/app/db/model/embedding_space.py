from datetime import datetime
from typing import TYPE_CHECKING
from uuid import UUID

from sqlalchemy import ForeignKey, Index, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, CreatedAt, Pk, TenantId
from app.db.enums import SpaceStatus, space_status_type

if TYPE_CHECKING:
    from app.db.model.collection import Collection


class EmbeddingSpace(Base):
    __tablename__ = "embedding_spaces"
    __table_args__ = (Index("embedding_spaces_coll_idx", "collection_id", "status"),)

    id: Mapped[Pk]
    org_id: Mapped[TenantId]
    env_id: Mapped[TenantId]
    collection_id: Mapped[UUID] = mapped_column(ForeignKey("collections.id", ondelete="CASCADE"))

    model_id: Mapped[str]
    dims: Mapped[int]
    status: Mapped[SpaceStatus] = mapped_column(
        space_status_type, server_default=text("'building'")
    )
    created_at: Mapped[CreatedAt]
    activated_at: Mapped[datetime | None]

    collection: Mapped[Collection] = relationship(
        back_populates="spaces", lazy="raise", foreign_keys=[collection_id]
    )
