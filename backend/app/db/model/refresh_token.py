from datetime import datetime
from enum import StrEnum
from typing import TYPE_CHECKING
from uuid import UUID

from sqlalchemy import ForeignKey, Index
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, CreatedAt, Pk

if TYPE_CHECKING:
    from app.db.model.user import User


class RevokedReason(StrEnum):
    rotated = "rotated"
    logout = "logout"
    password_change = "password_change"
    reuse_detected = "reuse_detected"
    membership_removed = "membership_removed"


class RefreshToken(Base):
    __tablename__ = "refresh_tokens"
    __table_args__ = (
        Index("refresh_tokens_hash_uq", "token_hash", unique=True),
        Index("refresh_tokens_user_idx", "user_id"),
        Index("refresh_tokens_expiry_idx", "expires_at"),
    )

    id: Mapped[Pk]
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    org_id: Mapped[UUID] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"))

    token_hash: Mapped[str]

    created_at: Mapped[CreatedAt]
    expires_at: Mapped[datetime]
    revoked_at: Mapped[datetime | None]
    revoked_reason: Mapped[str | None]

    user: Mapped[User] = relationship(back_populates="refresh_tokens", lazy="raise")

    @property
    def is_active(self) -> bool:
        return self.revoked_at is None

    @property
    def was_rotated(self) -> bool:
        return self.revoked_reason == RevokedReason.rotated
