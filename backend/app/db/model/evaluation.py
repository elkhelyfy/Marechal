from datetime import datetime
from typing import TYPE_CHECKING, Any
from uuid import UUID

from sqlalchemy import ForeignKey, UniqueConstraint, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, CreatedAt, Pk, TenantId
from app.db.enums import JobStatus, job_status_type

if TYPE_CHECKING:
    from app.db.model.collection import Collection


class EvalSuite(Base):
    __tablename__ = "eval_suites"
    __table_args__ = (UniqueConstraint("collection_id", "name"),)

    id: Mapped[Pk]
    org_id: Mapped[TenantId]
    env_id: Mapped[TenantId]
    collection_id: Mapped[UUID] = mapped_column(ForeignKey("collections.id", ondelete="CASCADE"))
    name: Mapped[str]
    created_at: Mapped[CreatedAt]

    collection: Mapped[Collection] = relationship(lazy="raise")
    questions: Mapped[list[EvalQuestion]] = relationship(
        back_populates="suite", lazy="raise", passive_deletes=True
    )
    runs: Mapped[list[EvalRun]] = relationship(
        back_populates="suite", lazy="raise", passive_deletes=True
    )


class EvalQuestion(Base):
    __tablename__ = "eval_questions"

    id: Mapped[Pk]
    suite_id: Mapped[UUID] = mapped_column(ForeignKey("eval_suites.id", ondelete="CASCADE"))
    org_id: Mapped[TenantId]
    env_id: Mapped[TenantId]

    question: Mapped[str]
    expected_answer: Mapped[str | None]
    expected_document: Mapped[UUID | None] = mapped_column(
        ForeignKey("documents.id", ondelete="SET NULL")
    )
    expected_page: Mapped[int | None]
    category: Mapped[str | None]
    language: Mapped[str | None]
    created_at: Mapped[CreatedAt]

    suite: Mapped[EvalSuite] = relationship(back_populates="questions", lazy="raise")


class EvalRun(Base):
    __tablename__ = "eval_runs"

    id: Mapped[Pk]
    suite_id: Mapped[UUID] = mapped_column(ForeignKey("eval_suites.id", ondelete="CASCADE"))
    org_id: Mapped[TenantId]
    env_id: Mapped[TenantId]

    model_spec: Mapped[dict[str, Any]] = mapped_column("model_config", JSONB)

    metrics: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    status: Mapped[JobStatus] = mapped_column(job_status_type, server_default=text("'queued'"))
    created_at: Mapped[CreatedAt]
    finished_at: Mapped[datetime | None]

    suite: Mapped[EvalSuite] = relationship(back_populates="runs", lazy="raise")
