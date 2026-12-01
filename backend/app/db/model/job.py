from datetime import datetime
from typing import TYPE_CHECKING
from uuid import UUID

from sqlalchemy import ForeignKey, Index, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, CreatedAt, JsonDict, Pk, TenantId
from app.db.enums import (
    JobItemStatus,
    JobKind,
    JobStatus,
    ProcessingType,
    job_item_status_type,
    job_kind_type,
    job_status_type,
    processing_type_type,
)

if TYPE_CHECKING:
    from app.db.model.collection import Collection


class Job(Base):
    __tablename__ = "jobs"
    __table_args__ = (
        Index(
            "jobs_env_status_idx",
            "env_id",
            "status",
            postgresql_where=text("status IN ('queued', 'running')"),
        ),
    )

    id: Mapped[Pk]
    org_id: Mapped[TenantId]
    env_id: Mapped[TenantId]
    collection_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("collections.id", ondelete="SET NULL")
    )

    kind: Mapped[JobKind] = mapped_column(job_kind_type)
    status: Mapped[JobStatus] = mapped_column(job_status_type, server_default=text("'queued'"))
    processing_type: Mapped[ProcessingType | None] = mapped_column(processing_type_type)
    params: Mapped[JsonDict]

    progress_message: Mapped[str | None]
    files_total: Mapped[int] = mapped_column(server_default=text("0"))
    files_indexed: Mapped[int] = mapped_column(server_default=text("0"))
    files_partial: Mapped[int] = mapped_column(server_default=text("0"))
    files_failed: Mapped[int] = mapped_column(server_default=text("0"))
    error_reason: Mapped[str | None]

    created_at: Mapped[CreatedAt]
    started_at: Mapped[datetime | None]
    finished_at: Mapped[datetime | None]

    collection: Mapped[Collection | None] = relationship(lazy="raise")
    items: Mapped[list[JobItem]] = relationship(
        back_populates="job", lazy="raise", passive_deletes=True
    )

    def derive_terminal_status(self) -> JobStatus:
        if self.files_failed == 0 and self.files_partial == 0:
            return JobStatus.completed
        if self.files_indexed == 0 and self.files_partial == 0:
            return JobStatus.failed
        return JobStatus.completed_with_failures


class JobItem(Base):
    __tablename__ = "job_items"
    __table_args__ = (Index("job_items_job_status_idx", "job_id", "status"),)

    id: Mapped[Pk]
    job_id: Mapped[UUID] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"))
    org_id: Mapped[TenantId]
    env_id: Mapped[TenantId]
    document_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("documents.id", ondelete="SET NULL")
    )

    source_ref: Mapped[str]
    status: Mapped[JobItemStatus] = mapped_column(
        job_item_status_type, server_default=text("'pending'")
    )
    error_reason: Mapped[str | None]
    attempts: Mapped[int] = mapped_column(server_default=text("0"))
    started_at: Mapped[datetime | None]
    finished_at: Mapped[datetime | None]

    job: Mapped[Job] = relationship(back_populates="items", lazy="raise")
