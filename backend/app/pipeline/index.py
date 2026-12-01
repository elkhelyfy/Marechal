import asyncio
import logging
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import UUID

from anyio import to_thread
from sqlalchemy import delete as sa_delete
from sqlalchemy import select

from app.ai import embed
from app.clients import meili, qdrant, s3
from app.core import metrics
from app.core.config import settings
from app.db.enums import ChunkType, DocumentStatus, ProcessingType
from app.db.model.chunk import Chunk
from app.db.model.document import Document
from app.db.session import tenant_session
from app.events import publish as events
from app.services import spaces as spaces_service

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class _Snapshot:
    document_id: UUID
    org_id: UUID
    env_id: UUID
    collection_id: UUID
    filename: str
    storage_key: str
    processing_type: ProcessingType


@dataclass(frozen=True, slots=True)
class IndexResult:
    document_id: UUID
    chunks: int
    pages: int
    space_id: UUID
    verdict: str
    verdict_reason: str
    lost_pages: tuple[int, ...] = ()
    model_read_pages: tuple[int, ...] = ()


async def _set_status(
    env_id: UUID,
    document_id: UUID,
    status: DocumentStatus,
    *,
    error_reason: str | None = None,
    page_count: int | None = None,
    indexed_at: datetime | None = None,
) -> None:
    async with tenant_session(env_id) as session:
        document = await session.get(Document, document_id)
        if document is None:
            return
        document.status = status
        if error_reason is not None:
            document.error_reason = error_reason[:2000]
        elif status is not DocumentStatus.failed:
            document.error_reason = None
        if page_count is not None:
            document.page_count = page_count
        if indexed_at is not None:
            document.indexed_at = indexed_at
        filename = document.filename

    await events.document_changed(env_id, document_id, status.value, filename=filename)


async def index_document(document_id: UUID, env_id: UUID) -> IndexResult:
    async with tenant_session(env_id) as session:
        document = await session.scalar(
            select(Document).where(
                Document.id == document_id,
                Document.env_id == env_id,
                Document.deleted_at.is_(None),
            )
        )
        if document is None:
            metrics.ingest_documents_total.labels(outcome="skipped").inc()
            logger.info("index_skipped_document_gone", extra={"document_id": str(document_id)})
            raise LookupError(f"document {document_id} is gone")

        snapshot = _Snapshot(
            document_id=document.id,
            org_id=document.org_id,
            env_id=document.env_id,
            collection_id=document.collection_id,
            filename=document.filename,
            storage_key=document.storage_key,
            processing_type=document.processing_type,
        )
        document.status = DocumentStatus.parsing

    await events.document_changed(
        env_id, document_id, DocumentStatus.parsing.value, filename=snapshot.filename
    )

    metrics.ingest_in_progress.inc()
    started = time.perf_counter()
    try:
        result = await _run(snapshot)
    except asyncio.CancelledError:
        logger.warning(
            "index_cancelled",
            extra={"document_id": str(document_id), "file": snapshot.filename},
        )
        metrics.ingest_documents_total.labels(outcome="cancelled").inc()
        await asyncio.shield(
            _set_status(
                env_id,
                document_id,
                DocumentStatus.failed,
                error_reason=(
                    "the worker stopped while this document was being indexed "
                    "(restart or shutdown) — re-index it"
                ),
            )
        )
        raise
    except Exception as exc:
        logger.exception(
            "index_failed",
            extra={"document_id": str(document_id), "file": snapshot.filename},
        )
        metrics.ingest_documents_total.labels(outcome="failed").inc()
        await _set_status(
            env_id,
            document_id,
            DocumentStatus.failed,
            error_reason=f"{type(exc).__name__}: {exc}",
        )
        raise
    finally:
        metrics.ingest_in_progress.dec()
        metrics.ingest_duration.observe(time.perf_counter() - started)

    metrics.ingest_documents_total.labels(outcome="done").inc()
    metrics.ingest_chunks.observe(result.chunks)
    metrics.ingest_pages.observe(result.pages)
    return result


async def _run(snapshot: _Snapshot) -> IndexResult:
    from app.pipeline import chunk as chunker
    from app.pipeline import context as context_stage
    from app.pipeline import figure_vectors, figures, gate, route, signals
    from app.pipeline import ocr as ocr_stage
    from app.pipeline import parse as parser
    from app.pipeline import provenance as prov

    with metrics.observe(metrics.ingest_stage_duration, stage="download"):
        data = await s3.get_bytes(snapshot.storage_key)

    with metrics.observe(metrics.ingest_stage_duration, stage="parse"):
        parsed = await to_thread.run_sync(parser.parse, data, snapshot.filename)
    blocks = parsed.blocks

    page_signals = [
        signals.evaluate(
            page_number=page.number,
            text=page.text,
            page_area=page.area,
            text_area=page.text_area,
            image_area=page.image_area,
        )
        for page in parsed.pages
    ]
    plan = route.plan(
        page_signals,
        processing_type=snapshot.processing_type,
        ocr_budget=settings.ocr_max_pages_per_document,
    )
    if plan.to_ocr or plan.dropped:
        logger.info(
            "ingest_routed",
            extra={"file": snapshot.filename, "plan": route.explain(plan)},
        )

    with metrics.observe(metrics.ingest_stage_duration, stage="ocr"):
        transcribed = await ocr_stage.run(plan, data=data, filename=snapshot.filename)
    del data
    blocks = blocks + transcribed.blocks

    provenance = prov.assemble(plan, page_signals, transcribed.records)

    advanced_only = snapshot.processing_type is ProcessingType.advanced
    image_only = bool(blocks) and all(b.kind == "image" for b in blocks)
    if settings.image_descriptions_enabled and advanced_only:
        with metrics.observe(metrics.ingest_stage_duration, stage="describe_images"):
            blocks = await parser.describe_images(blocks)
    else:
        blocks = [b for b in blocks if b.kind != "image"]

    with metrics.observe(metrics.ingest_stage_duration, stage="figures"):
        blocks = await figures.store(
            blocks, env_id=snapshot.env_id, document_id=snapshot.document_id
        )

    await _set_status(
        snapshot.env_id,
        snapshot.document_id,
        DocumentStatus.chunking,
        page_count=parsed.page_count or None,
    )
    with metrics.observe(metrics.ingest_stage_duration, stage="chunk"):
        text_chunks = chunker.chunk_blocks(blocks)

    if settings.contextual_enabled:
        with metrics.observe(metrics.ingest_stage_duration, stage="context"):
            text_chunks = await context_stage.enrich(
                text_chunks, filename=snapshot.filename, blocks=blocks
            )

    assessment = gate.assess(text_chunks, provenance)
    gate.log(assessment, filename=snapshot.filename, provenance=provenance)
    if not assessment.indexable:
        if not text_chunks and not settings.image_descriptions_enabled:
            raise ValueError(
                "this document is an image and IMAGE_DESCRIPTIONS_ENABLED is false, "
                "so there is nothing to index"
            )
        if not text_chunks and snapshot.processing_type is ProcessingType.basic:
            raise ValueError(
                "this document holds only images, and basic indexing does not let a "
                "model read them — upload it again with advanced indexing"
            )
        if not text_chunks and image_only:
            raise ValueError(
                f"this document is an image, and MODEL_VISION ({settings.model_vision}) "
                "returned no description for it — the file is readable, the vision call "
                "is what failed"
            )
        raise ValueError(assessment.reason)

    await _set_status(snapshot.env_id, snapshot.document_id, DocumentStatus.embedding)
    with metrics.observe(metrics.ingest_stage_duration, stage="embed"):
        vectors = await embed.embed_texts([c.embedding_text() for c in text_chunks])

    await _set_status(snapshot.env_id, snapshot.document_id, DocumentStatus.indexing)

    store_started = time.perf_counter()

    async with tenant_session(snapshot.env_id) as session:
        space = await spaces_service.ensure_active_space(
            session,
            org_id=snapshot.org_id,
            env_id=snapshot.env_id,
            collection_id=snapshot.collection_id,
        )
        space_id = space.id

        await session.execute(
            sa_delete(Chunk).where(
                Chunk.document_id == snapshot.document_id,
                Chunk.env_id == snapshot.env_id,
            )
        )

        rows = [
            Chunk(
                org_id=snapshot.org_id,
                env_id=snapshot.env_id,
                collection_id=snapshot.collection_id,
                document_id=snapshot.document_id,
                chunk_index=c.chunk_index,
                chunk_type=ChunkType(c.chunk_type),
                text=c.text,
                contextual_header=c.contextual_header,
                page_number=c.page_number,
                bbox=c.bbox,
                token_count=c.token_count,
                figure_key=c.figure_key,
            )
            for c in text_chunks
        ]
        session.add_all(rows)
        await session.flush()
        chunk_ids = [row.id for row in rows]

    await qdrant.delete_document(space_id, snapshot.document_id)
    await meili.delete_document(snapshot.collection_id, snapshot.document_id)

    await qdrant.upsert_chunks(
        space_id,
        chunk_ids=chunk_ids,
        vectors=vectors,
        payloads=[
            {
                "document_id": str(snapshot.document_id),
                "collection_id": str(snapshot.collection_id),
                "env_id": str(snapshot.env_id),
                "org_id": str(snapshot.org_id),
                "chunk_index": c.chunk_index,
                "page_number": c.page_number,
                "chunk_type": c.chunk_type,
            }
            for c in text_chunks
        ],
    )

    await meili.ensure_index(snapshot.collection_id)
    await meili.index_chunks(
        snapshot.collection_id,
        [
            {
                "id": str(chunk_id),
                "text": c.text,
                "contextual_header": c.contextual_header,
                "chunk_type": c.chunk_type,
                "document_id": str(snapshot.document_id),
                "collection_id": str(snapshot.collection_id),
                "env_id": str(snapshot.env_id),
                "filename": snapshot.filename,
                "page_number": c.page_number,
                "chunk_index": c.chunk_index,
            }
            for chunk_id, c in zip(chunk_ids, text_chunks, strict=True)
        ],
    )

    with metrics.observe(metrics.ingest_stage_duration, stage="figure_vectors"):
        await figure_vectors.store(
            [
                figure_vectors.Figure(
                    chunk_id=chunk_id,
                    figure_key=c.figure_key,
                    chunk_index=c.chunk_index,
                    page_number=c.page_number,
                )
                for chunk_id, c in zip(chunk_ids, text_chunks, strict=True)
                if c.figure_key
            ],
            space_id=space_id,
            org_id=snapshot.org_id,
            env_id=snapshot.env_id,
            collection_id=snapshot.collection_id,
            document_id=snapshot.document_id,
        )

    await _set_status(
        snapshot.env_id,
        snapshot.document_id,
        DocumentStatus.done,
        indexed_at=datetime.now(UTC),
        error_reason=(None if assessment.verdict is gate.Verdict.ok else assessment.reason),
    )
    metrics.ingest_stage_duration.labels(stage="store").observe(time.perf_counter() - store_started)

    from app.services import query as query_service

    await query_service.invalidate_cache(snapshot.collection_id)

    page_count = parsed.page_count

    logger.info(
        "indexed",
        extra={
            "document_id": str(snapshot.document_id),
            "file": snapshot.filename,
            "pages": page_count,
            "chunks": len(text_chunks),
            "tables": sum(1 for c in text_chunks if c.chunk_type == "table"),
            "image_captions": sum(1 for c in text_chunks if c.chunk_type == "image_caption"),
            "figures_kept": sum(1 for c in text_chunks if c.figure_key),
            "space_id": str(space_id),
            "model": settings.model_embed,
            "processing_type": snapshot.processing_type.value,
            "verdict": assessment.verdict.value,
            "provenance": provenance.summary(),
        },
    )
    return IndexResult(
        document_id=snapshot.document_id,
        chunks=len(text_chunks),
        pages=page_count,
        space_id=space_id,
        verdict=assessment.verdict.value,
        verdict_reason=assessment.reason,
        lost_pages=assessment.lost_pages,
        model_read_pages=provenance.read_by_model,
    )
