from sqlalchemy import UniqueConstraint
from sqlalchemy.orm import Mapped

from app.db.base import Base, CreatedAt, Pk, TenantId, UpdatedAt


class Parser(Base):
    __tablename__ = "parsers"
    __table_args__ = (UniqueConstraint("env_id", "name"),)

    id: Mapped[Pk]
    org_id: Mapped[TenantId]
    env_id: Mapped[TenantId]
    name: Mapped[str]
    description: Mapped[str | None]
    storage_key: Mapped[str]
    created_at: Mapped[CreatedAt]
    updated_at: Mapped[UpdatedAt]
