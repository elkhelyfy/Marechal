from typing import TYPE_CHECKING
from uuid import UUID

from sqlalchemy import ForeignKey, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, CreatedAt, Pk
from app.db.enums import EnvironmentKind, environment_kind_type

if TYPE_CHECKING:
    from app.db.model.organization import Organization


class Environment(Base):
    __tablename__ = "environments"
    __table_args__ = (UniqueConstraint("org_id", "kind"),)

    id: Mapped[Pk]
    org_id: Mapped[UUID] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"))
    kind: Mapped[EnvironmentKind] = mapped_column(environment_kind_type)
    created_at: Mapped[CreatedAt]

    organization: Mapped[Organization] = relationship(back_populates="environments", lazy="raise")
