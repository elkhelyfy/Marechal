import logging
from collections.abc import Sequence
from dataclasses import dataclass
from uuid import UUID

from arq.constants import default_queue_name, health_check_key_suffix
from arq.utils import timestamp_ms
from redis.exceptions import RedisError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.clients import redis
from app.core.exceptions import Conflict, NotFound, UpstreamError, ValidationFailed
from app.core.scope import Scope
from app.db.enums import DocumentStatus, JobKind
from app.db.model.collection import Collection
from app.db.model.document import Document
from app.db.model.job import Job
from app.services import collections as collections_service
from app.services import jobs as jobs_service

logger = logging.getLogger(__name__)

INDEX_TASK = "index_document_task"

_IN_FLIGHT = frozenset(
    {
        DocumentStatus.queued,
        DocumentStatus.parsing,
        DocumentStatus.chunking,
        DocumentStatus.embedding,
        DocumentStatus.indexing,
    }
)

_HEALTH_KEY = f"{default_queue_name}{health_check_key_suffix}"


async def enqueue_index(
    session: AsyncSession,
    scope: Scope,
    *,
    collection_name: str,
    document_id: UUID,
    force: bool = False,
) -> tuple[Document, Job]:
    collection_id = await collections_service.resolve_collection_id(
        session, scope, name=collection_name
    )
    document = await session.scalar(
        select(Document).where(
            Document.id == document_id,
            Document.env_id == scope.env_id,
            Document.collection_id == collection_id,
            Document.deleted_at.is_(None),
        )
    )
    if document is None:
        raise NotFound(f"no document '{document_id}' in collection '{collection_name}'")

    if document.status in _IN_FLIGHT:
        raise Conflict(
            f"this document is already being indexed (status: {document.status.value})",
            code="index_in_flight",
        )
    if document.status is DocumentStatus.done and not force:
        raise Conflict(
            "this document is already indexed; pass force=true to re-index it",
            code="already_indexed",
        )

    job, job_items = await jobs_service.create_index_job(
        session,
        scope,
        collection_id=collection_id,
        items=[jobs_service.NewItem(source_ref=document.filename, document_id=document.id)],
        kind=JobKind.index_upload,
        processing_type=document.processing_type,
        params={"document_id": str(document.id), "force": force},
    )
    job_item_id = job_items[0].id

    try:
        pool = await redis.arq_pool()
        enqueued = await pool.enqueue_job(
            INDEX_TASK,
            str(document.id),
            str(scope.env_id),
            str(job_item_id),
        )
    except (RedisError, OSError) as exc:
        logger.error("enqueue_failed", extra={"document_id": str(document_id), "error": str(exc)})
        raise UpstreamError("the job queue is unavailable; the document was not queued") from exc

    document.status = DocumentStatus.queued
    document.error_reason = None
    logger.info(
        "index_enqueued",
        extra={
            "document_id": str(document.id),
            "job_id": str(job.id),
            "arq_job_id": getattr(enqueued, "job_id", None),
            "force": force,
        },
    )
    return document, job


@dataclass(frozen=True, slots=True)
class BatchRejection:
    document_id: UUID
    reason: str


async def enqueue_index_batch(
    session: AsyncSession,
    scope: Scope,
    *,
    collection_name: str,
    document_ids: Sequence[UUID],
    force: bool = False,
) -> tuple[Job, list[Document], list[BatchRejection]]:
    collection_id = await collections_service.resolve_collection_id(
        session, scope, name=collection_name
    )
    wanted = list(dict.fromkeys(document_ids))
    rows = (
        await session.scalars(
            select(Document).where(
                Document.id.in_(wanted),
                Document.env_id == scope.env_id,
                Document.collection_id == collection_id,
                Document.deleted_at.is_(None),
            )
        )
    ).all()
    found: dict[UUID, Document] = {document.id: document for document in rows}

    eligible: list[Document] = []
    rejections: list[BatchRejection] = []
    for document_id in wanted:
        document = found.get(document_id)
        if document is None:
            rejections.append(
                BatchRejection(document_id, f"no document '{document_id}' in this collection")
            )
        elif document.status in _IN_FLIGHT:
            rejections.append(
                BatchRejection(
                    document_id,
                    f"already being indexed (status: {document.status.value})",
                )
            )
        elif document.status is DocumentStatus.done and not force:
            rejections.append(
                BatchRejection(document_id, "already indexed; pass force to re-index")
            )
        else:
            eligible.append(document)

    if not eligible:
        detail = "; ".join(f"{r.document_id}: {r.reason}" for r in rejections[:5])
        raise ValidationFailed(
            f"none of the {len(wanted)} documents can be indexed — {detail}",
            code="nothing_to_index",
        )

    job, job_items = await jobs_service.create_index_job(
        session,
        scope,
        collection_id=collection_id,
        items=[
            jobs_service.NewItem(source_ref=document.filename, document_id=document.id)
            for document in eligible
        ],
        kind=JobKind.index_upload,
        processing_type=eligible[0].processing_type,
        params={"force": force},
    )

    try:
        pool = await redis.arq_pool()
        enqueued: list[str] = []
        for document, item in zip(eligible, job_items, strict=True):
            task = await pool.enqueue_job(
                INDEX_TASK,
                str(document.id),
                str(scope.env_id),
                str(item.id),
            )
            enqueued.append(getattr(task, "job_id", None) or "?")
    except (RedisError, OSError) as exc:
        logger.error("enqueue_failed", extra={"job_id": str(job.id), "error": str(exc)})
        raise UpstreamError("the job queue is unavailable; no document was queued") from exc

    for document in eligible:
        document.status = DocumentStatus.queued
        document.error_reason = None

    logger.info(
        "index_batch_enqueued",
        extra={
            "job_id": str(job.id),
            "queued": len(eligible),
            "rejected": len(rejections),
            "arq_job_ids": enqueued,
            "force": force,
        },
    )
    return job, eligible, rejections


@dataclass(frozen=True, slots=True)
class WorkerStatus:
    alive: bool
    reachable: bool
    queue_depth: int | None
    detail: str | None


async def worker_status() -> WorkerStatus:
    try:
        raw = await redis.client.get(_HEALTH_KEY)
        depth = await redis.client.zcount(default_queue_name, "-inf", timestamp_ms())
    except (RedisError, OSError) as exc:
        logger.warning("worker_status_unavailable", extra={"error": str(exc)})
        return WorkerStatus(alive=False, reachable=False, queue_depth=None, detail=None)

    return WorkerStatus(
        alive=raw is not None,
        reachable=True,
        queue_depth=int(depth),
        detail=raw.decode(errors="replace") if isinstance(raw, bytes) else raw,
    )


async def list_active_documents(session: AsyncSession, scope: Scope) -> list[tuple[Document, str]]:
    rows = (
        await session.execute(
            select(Document, Collection.name)
            .join(Collection, Collection.id == Document.collection_id)
            .where(
                Document.env_id == scope.env_id,
                Document.deleted_at.is_(None),
                Document.status.in_(_IN_FLIGHT),
                Collection.deleted_at.is_(None),
            )
            .order_by(Document.created_at)
        )
    ).all()
    return [(document, name) for document, name in (row._tuple() for row in rows)]
