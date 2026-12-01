from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, CreatedAt, Pk

if TYPE_CHECKING:
    from app.db.model.org_membership import OrgMembership
    from app.db.model.refresh_token import RefreshToken


class User(Base):
    __tablename__ = "users"

    id: Mapped[Pk]
    email: Mapped[str] = mapped_column(unique=True)
    name: Mapped[str | None]
    password_hash: Mapped[str | None]

    must_change_password: Mapped[bool] = mapped_column(server_default=text("false"))

    created_at: Mapped[CreatedAt]
    last_login_at: Mapped[datetime | None]

    memberships: Mapped[list[OrgMembership]] = relationship(
        back_populates="user",
        lazy="raise",
        passive_deletes=True,
    )
    refresh_tokens: Mapped[list[RefreshToken]] = relationship(
        back_populates="user",
        lazy="raise",
        passive_deletes=True,
    )
