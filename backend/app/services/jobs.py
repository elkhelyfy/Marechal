import logging
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import Conflict, NotFound
from app.core.scope import Scope
from app.db.enums import DocumentStatus, JobItemStatus, JobKind, JobStatus, ProcessingType
from app.db.model.document import Document
from app.db.model.job import Job, JobItem
from app.db.session import tenant_session
from app.events import publish as events

logger = logging.getLogger(__name__)

DEFAULT_PAGE_SIZE = 50
MAX_PAGE_SIZE = 200

_OPEN_STATUSES = (JobStatus.queued, JobStatus.running)


@dataclass(frozen=True, slots=True)
class NewItem:
    source_ref: str
    document_id: UUID | None = None


async def create_index_job(
    session: AsyncSession,
    scope: Scope,
    *,
    collection_id: UUID,
    items: Sequence[NewItem],
    kind: JobKind = JobKind.index_upload,
    processing_type: ProcessingType | None = None,
    params: dict[str, Any] | None = None,
) -> tuple[Job, list[JobItem]]:
    job = Job(
        org_id=scope.org_id,
        env_id=scope.env_id,
        collection_id=collection_id,
        kind=kind,
        status=JobStatus.queued,
        processing_type=processing_type,
        params=params or {},
        files_total=len(items),
    )
    session.add(job)
    await session.flush()

    rows = [
        JobItem(
            job_id=job.id,
            org_id=scope.org_id,
            env_id=scope.env_id,
            document_id=item.document_id,
            source_ref=item.source_ref,
            status=JobItemStatus.pending,
        )
        for item in items
    ]
    session.add_all(rows)
    await session.flush()
    return job, rows


async def get_job(
    session: AsyncSession, scope: Scope, *, job_id: UUID
) -> tuple[Job, list[JobItem]]:
    job = await session.scalar(select(Job).where(Job.id == job_id, Job.env_id == scope.env_id))
    if job is None:
        raise NotFound(f"no job '{job_id}' in {scope.kind.value}")

    items = list(
        await session.scalars(
            select(JobItem)
            .where(JobItem.job_id == job.id, JobItem.env_id == scope.env_id)
            .order_by(JobItem.id)
        )
    )
    return job, items


async def list_jobs(
    session: AsyncSession,
    scope: Scope,
    *,
    status: JobStatus | None = None,
    collection_id: UUID | None = None,
    limit: int = DEFAULT_PAGE_SIZE,
    cursor: UUID | None = None,
) -> tuple[list[Job], UUID | None]:
    query = select(Job).where(Job.env_id == scope.env_id)
    if status is not None:
        query = query.where(Job.status == status)
    if collection_id is not None:
        query = query.where(Job.collection_id == collection_id)
    if cursor is not None:
        query = query.where(Job.id < cursor)

    rows = list(await session.scalars(query.order_by(Job.id.desc()).limit(limit + 1)))
    if len(rows) > limit:
        return rows[:limit], rows[limit - 1].id
    return rows, None


async def cancel_job(session: AsyncSession, scope: Scope, *, job_id: UUID) -> Job:
    job = await session.scalar(select(Job).where(Job.id == job_id, Job.env_id == scope.env_id))
    if job is None:
        raise NotFound(f"no job '{job_id}' in {scope.kind.value}")

    if job.status is JobStatus.cancelled:
        return job
    if job.status is not JobStatus.queued:
        raise Conflict(
            f"this job is {job.status.value} and can no longer be cancelled",
            code="job_not_cancellable",
        )

    now = datetime.now(UTC)
    job.status = JobStatus.cancelled
    job.finished_at = now
    job.progress_message = "cancelled before any file was processed"

    pending_documents = select(JobItem.document_id).where(
        JobItem.job_id == job.id,
        JobItem.env_id == scope.env_id,
        JobItem.status == JobItemStatus.pending,
        JobItem.document_id.is_not(None),
    )
    await session.execute(
        update(Document)
        .where(
            Document.id.in_(pending_documents),
            Document.env_id == scope.env_id,
            Document.status == DocumentStatus.queued,
        )
        .values(status=DocumentStatus.pending, error_reason=None)
    )

    await session.execute(
        update(JobItem)
        .where(
            JobItem.job_id == job.id,
            JobItem.env_id == scope.env_id,
            JobItem.status == JobItemStatus.pending,
        )
        .values(status=JobItemStatus.failed, error_reason="cancelled", finished_at=now)
    )
    return job


@dataclass(frozen=True, slots=True)
class ClaimedItem:
    job_id: UUID
    document_id: UUID | None
    attempts: int


async def claim_item(env_id: UUID, job_item_id: UUID) -> ClaimedItem | None:
    async with tenant_session(env_id) as session:
        item = await session.get(JobItem, job_item_id)
        if item is None or item.env_id != env_id:
            return None

        job = await session.get(Job, item.job_id)
        if job is None or job.status is JobStatus.cancelled:
            logger.info("job_item_skipped", extra={"job_item_id": str(job_item_id)})
            return None

        now = datetime.now(UTC)
        item.status = JobItemStatus.running
        item.attempts += 1
        item.started_at = item.started_at or now
        item.error_reason = None

        if job.status is JobStatus.queued:
            job.status = JobStatus.running
            job.started_at = job.started_at or now

        return ClaimedItem(job_id=job.id, document_id=item.document_id, attempts=item.attempts)


async def item_succeeded(env_id: UUID, job_item_id: UUID, *, reason: str | None = None) -> None:
    await _finish_item(env_id, job_item_id, JobItemStatus.done, reason=reason)


async def item_failed(env_id: UUID, job_item_id: UUID, *, reason: str) -> None:
    await _finish_item(env_id, job_item_id, JobItemStatus.failed, reason=reason)


async def _finish_item(
    env_id: UUID,
    job_item_id: UUID,
    status: JobItemStatus,
    *,
    reason: str | None = None,
) -> None:
    finished: tuple[UUID, str] | None = None

    async with tenant_session(env_id) as session:
        item = await session.get(JobItem, job_item_id)
        if item is None or item.env_id != env_id:
            return
        if item.status in (JobItemStatus.done, JobItemStatus.failed):
            return

        now = datetime.now(UTC)
        item.status = status
        item.finished_at = now
        if reason is not None:
            item.error_reason = reason[:2000]

        if status is JobItemStatus.done:
            column = Job.files_partial if reason is not None else Job.files_indexed
        else:
            column = Job.files_failed
        await session.execute(
            update(Job)
            .where(Job.id == item.job_id, Job.env_id == env_id)
            .values({column: column + 1})
        )

        job = await session.get(Job, item.job_id, populate_existing=True)
        if job is None:
            return

        job.progress_message = _summarise(job)
        if job.status is not JobStatus.cancelled and (
            job.files_indexed + job.files_partial + job.files_failed >= job.files_total
        ):
            job.status = job.derive_terminal_status()
            job.finished_at = now
            finished = (job.id, job.status.value)

    if finished is not None:
        await events.job_changed(env_id, finished[0], finished[1])


def _summarise(job: Job) -> str:
    done = job.files_indexed + job.files_partial + job.files_failed
    if job.files_failed and job.files_partial:
        return (
            f"{done}/{job.files_total} files processed, "
            f"{job.files_failed} failed, {job.files_partial} partial"
        )
    if job.files_failed:
        return f"{done}/{job.files_total} files processed, {job.files_failed} failed"
    if job.files_partial:
        return f"{done}/{job.files_total} files processed, {job.files_partial} partial"
    return f"{done}/{job.files_total} files processed"


async def count_open_jobs(session: AsyncSession, scope: Scope) -> int:
    return (
        await session.scalar(
            select(func.count(Job.id)).where(
                Job.env_id == scope.env_id, Job.status.in_(_OPEN_STATUSES)
            )
        )
    ) or 0
