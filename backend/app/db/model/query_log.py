from uuid import UUID

from sqlalchemy import REAL, ForeignKey, Index, text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, CreatedAt, Pk, TenantId


class QueryLog(Base):
    __tablename__ = "query_logs"
    __table_args__ = (
        Index("query_logs_env_time_idx", "env_id", text("created_at DESC")),
        Index("query_logs_key_time_idx", "api_key_id", text("created_at DESC")),
    )

    id: Mapped[Pk]
    org_id: Mapped[TenantId]
    env_id: Mapped[TenantId]
    collection_id: Mapped[UUID | None]
    api_key_id: Mapped[UUID | None] = mapped_column(ForeignKey("api_keys.id", ondelete="SET NULL"))

    query_text: Mapped[str]
    latency_ms: Mapped[int | None]
    result_count: Mapped[int | None]
    top_score: Mapped[float | None] = mapped_column(REAL)
    refused: Mapped[bool] = mapped_column(server_default=text("false"))
    generated: Mapped[bool] = mapped_column(server_default=text("false"))
    created_at: Mapped[CreatedAt]
