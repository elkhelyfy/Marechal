import asyncio
import logging
from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai import embed, image_embed
from app.clients import meili, qdrant
from app.core import metrics
from app.core.config import settings
from app.db.model.chunk import Chunk
from app.db.model.document import Document
from app.retrieval import rerank as rerank_stage
from app.retrieval.fuse import FusedHit, reciprocal_rank_fusion

logger = logging.getLogger(__name__)

_DELETED_HEADROOM = 3


@dataclass(frozen=True, slots=True)
class Retrieved:
    chunk_id: UUID
    document_id: UUID
    filename: str
    chunk_index: int
    page_number: int | None
    text: str
    score: float
    dense_rank: int | None
    lexical_rank: int | None
    image_rank: int | None
    chunk_type: str
    mime_type: str
    storage_key: str
    figure_key: str | None


@dataclass(frozen=True, slots=True)
class RetrievalOutcome:
    hits: list[Retrieved]
    grounding: float | None


async def retrieve(
    session: AsyncSession,
    *,
    env_id: UUID,
    collection_id: UUID,
    space_id: UUID | None,
    question: str,
    top_k: int | None = None,
    candidates: int | None = None,
    document_id: UUID | None = None,
    dense_weight: float | None = None,
    lexical_weight: float | None = None,
    image_weight: float | None = None,
) -> RetrievalOutcome:
    with metrics.observe(metrics.retrieval_stage_duration, stage="total"):
        return await _retrieve(
            session,
            env_id=env_id,
            collection_id=collection_id,
            space_id=space_id,
            question=question,
            top_k=top_k,
            candidates=candidates,
            document_id=document_id,
            dense_weight=dense_weight,
            lexical_weight=lexical_weight,
            image_weight=image_weight,
        )


async def _retrieve(
    session: AsyncSession,
    *,
    env_id: UUID,
    collection_id: UUID,
    space_id: UUID | None,
    question: str,
    top_k: int | None = None,
    candidates: int | None = None,
    document_id: UUID | None = None,
    dense_weight: float | None = None,
    lexical_weight: float | None = None,
    image_weight: float | None = None,
) -> RetrievalOutcome:
    fetch = candidates if candidates is not None else settings.top_k_retrieve
    keep = top_k if top_k is not None else settings.top_k_rerank

    image_on = image_embed.enabled() and space_id is not None

    weights: tuple[float, ...] = (
        settings.hybrid_dense_weight if dense_weight is None else dense_weight,
        settings.hybrid_lexical_weight if lexical_weight is None else lexical_weight,
    )
    if image_on:
        weights += (settings.hybrid_image_weight if image_weight is None else image_weight,)

    with metrics.observe(metrics.retrieval_stage_duration, stage="embed_query"):
        query_vector, image_vector = await _embed_question(question, image_on=image_on)

    dense_task = (
        qdrant.search(space_id, vector=query_vector, limit=fetch, document_id=document_id)
        if space_id is not None
        else _empty()
    )
    lexical_task = meili.search(collection_id, query=question, limit=fetch, document_id=document_id)
    image_task = (
        qdrant.search_images(space_id, vector=image_vector, limit=fetch, document_id=document_id)
        if image_vector is not None and space_id is not None
        else _empty()
    )

    with metrics.observe(metrics.retrieval_stage_duration, stage="search"):
        dense_result, lexical_result, image_result = await asyncio.gather(
            dense_task, lexical_task, image_task, return_exceptions=True
        )

    dense = _unwrap(dense_result, half="dense")
    lexical = _unwrap(lexical_result, half="lexical")
    image = _unwrap(image_result, half="image")

    metrics.retrieval_hits.labels(stage="dense").observe(len(dense))
    metrics.retrieval_hits.labels(stage="lexical").observe(len(lexical))
    if image_on:
        metrics.retrieval_hits.labels(stage="image").observe(len(image))

    if not dense and not lexical and not image:
        metrics.retrieval_empty_total.inc()
        logger.info(
            "retrieve_empty",
            extra={"collection_id": str(collection_id), "space_id": str(space_id)},
        )
        return RetrievalOutcome(hits=[], grounding=None)

    dense_top = max((score for _, score in dense), default=None)

    ranked = [
        [chunk_id for chunk_id, _ in dense],
        [chunk_id for chunk_id, _ in lexical],
    ]
    if image_on:
        ranked.append([chunk_id for chunk_id, _ in image])

    fused = reciprocal_rank_fusion(
        *ranked,
        weights=weights,
        limit=_candidate_pool(keep),
    )

    metrics.retrieval_hits.labels(stage="fused").observe(len(fused))
    metrics.retrieval_hits.labels(stage="both_halves").observe(
        sum(1 for hit in fused if hit.in_both)
    )

    with metrics.observe(metrics.retrieval_stage_duration, stage="hydrate"):
        hydrated = await _load_chunks(
            session, env_id=env_id, collection_id=collection_id, hits=fused
        )
    metrics.retrieval_hits.labels(stage="hydrated").observe(len(hydrated))

    with metrics.observe(metrics.retrieval_stage_duration, stage="rerank"):
        order, rerank_top = await rerank_stage.rerank(
            question, [item.text for item in hydrated], keep=keep
        )
    final = [hydrated[position] for position in order]
    metrics.retrieval_hits.labels(stage="kept").observe(len(final))

    grounding = rerank_top if rerank_top is not None else dense_top

    logger.info(
        "retrieved",
        extra={
            "collection_id": str(collection_id),
            "dense_hits": len(dense),
            "lexical_hits": len(lexical),
            **({"image_hits": len(image)} if image_on else {}),
            "fused": len(fused),
            "candidates": len(hydrated),
            "kept": len(final),
            "both_halves": sum(1 for h in fused if h.in_both),
            "grounding": grounding,
            "weights": "/".join(f"{w:g}" for w in weights),
        },
    )
    return RetrievalOutcome(hits=final, grounding=grounding)


def _candidate_pool(keep: int) -> int:
    if settings.rerank_enabled:
        return max(settings.rerank_candidates, keep)
    return keep * _DELETED_HEADROOM


async def _empty() -> list[tuple[UUID, float]]:
    return []


async def _embed_question(
    question: str, *, image_on: bool
) -> tuple[list[float], list[float] | None]:
    if not image_on:
        return await embed.embed_query(question), None

    text_result, image_result = await asyncio.gather(
        embed.embed_query(question),
        image_embed.embed_query(question),
        return_exceptions=True,
    )

    if isinstance(text_result, BaseException):
        raise text_result

    if isinstance(image_result, BaseException):
        metrics.retrieval_half_failures_total.labels(half="image_query").inc()
        logger.warning(
            "image_query_embed_failed",
            extra={"error": f"{type(image_result).__name__}: {image_result}"},
        )
        return text_result, None

    return text_result, image_result


def _unwrap(result: object, *, half: str) -> list[tuple[UUID, float]]:
    if isinstance(result, BaseException):
        metrics.retrieval_half_failures_total.labels(half=half).inc()
        logger.warning(
            "retrieval_half_failed",
            extra={"half": half, "error": f"{type(result).__name__}: {result}"},
        )
        return []
    return result


async def _load_chunks(
    session: AsyncSession,
    *,
    env_id: UUID,
    collection_id: UUID,
    hits: list[FusedHit],
) -> list[Retrieved]:
    if not hits:
        return []

    by_id = {hit.chunk_id: hit for hit in hits}
    rows = (
        await session.execute(
            select(
                Chunk.id,
                Chunk.document_id,
                Chunk.chunk_index,
                Chunk.page_number,
                Chunk.text,
                Chunk.chunk_type,
                Chunk.figure_key,
                Document.filename,
                Document.mime_type,
                Document.storage_key,
            )
            .join(Document, Document.id == Chunk.document_id)
            .where(
                Chunk.id.in_(list(by_id)),
                Chunk.env_id == env_id,
                Chunk.collection_id == collection_id,
                Document.deleted_at.is_(None),
            )
        )
    ).all()

    retrieved = [
        Retrieved(
            chunk_id=row.id,
            document_id=row.document_id,
            filename=row.filename,
            chunk_index=row.chunk_index,
            page_number=row.page_number,
            text=row.text,
            score=by_id[row.id].score,
            dense_rank=by_id[row.id].dense_rank,
            lexical_rank=by_id[row.id].lexical_rank,
            image_rank=by_id[row.id].image_rank,
            chunk_type=row.chunk_type.value,
            mime_type=row.mime_type,
            storage_key=row.storage_key,
            figure_key=row.figure_key,
        )
        for row in rows
    ]

    order = {hit.chunk_id: position for position, hit in enumerate(hits)}
    retrieved.sort(key=lambda r: order[r.chunk_id])
    return retrieved
