from datetime import datetime
from typing import TYPE_CHECKING
from uuid import UUID

from sqlalchemy import CheckConstraint, ForeignKey, Index, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, CreatedAt, Pk

if TYPE_CHECKING:
    from app.db.model.document import Document
    from app.db.model.embedding_space import EmbeddingSpace
    from app.db.model.parser import Parser


class Collection(Base):
    __tablename__ = "collections"
    __table_args__ = (
        CheckConstraint(
            r"name ~ '^[a-z0-9][a-z0-9_-]{0,62}$'",
            name="collections_name_check",
        ),
        Index(
            "collections_env_name_uq",
            "env_id",
            "name",
            unique=True,
            postgresql_where=text("deleted_at IS NULL"),
        ),
        Index("collections_org_idx", "org_id"),
    )

    id: Mapped[Pk]
    org_id: Mapped[UUID] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"))
    env_id: Mapped[UUID] = mapped_column(ForeignKey("environments.id", ondelete="CASCADE"))

    name: Mapped[str]
    title: Mapped[str | None]
    description: Mapped[str | None]

    active_space_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("embedding_spaces.id", name="collections_active_space_fk", use_alter=True)
    )
    parser_id: Mapped[UUID | None] = mapped_column(
        ForeignKey(
            "parsers.id",
            ondelete="SET NULL",
            name="collections_parser_fk",
            use_alter=True,
        )
    )

    created_at: Mapped[CreatedAt]
    deleted_at: Mapped[datetime | None]

    documents: Mapped[list[Document]] = relationship(
        back_populates="collection", lazy="raise", passive_deletes=True
    )
    spaces: Mapped[list[EmbeddingSpace]] = relationship(
        back_populates="collection",
        lazy="raise",
        passive_deletes=True,
        foreign_keys="EmbeddingSpace.collection_id",
    )
    active_space: Mapped[EmbeddingSpace | None] = relationship(
        lazy="raise", foreign_keys=[active_space_id]
    )
    parser: Mapped[Parser | None] = relationship(lazy="raise", foreign_keys=[parser_id])

    @property
    def is_deleted(self) -> bool:
        return self.deleted_at is not None
