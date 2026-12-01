from typing import TYPE_CHECKING

from sqlalchemy.orm import Mapped, relationship

from app.db.base import Base, CreatedAt, Pk

if TYPE_CHECKING:
    from app.db.model.environment import Environment
    from app.db.model.org_membership import OrgMembership


class Organization(Base):
    __tablename__ = "organizations"

    id: Mapped[Pk]
    name: Mapped[str]
    created_at: Mapped[CreatedAt]

    environments: Mapped[list[Environment]] = relationship(
        back_populates="organization",
        lazy="raise",
        passive_deletes=True,
    )
    memberships: Mapped[list[OrgMembership]] = relationship(
        back_populates="organization",
        lazy="raise",
        passive_deletes=True,
    )
