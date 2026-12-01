import hashlib
import logging
import time
from dataclasses import asdict, dataclass
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.ai import generate, image_embed
from app.clients import redis
from app.core import metrics
from app.core.config import settings
from app.core.scope import Scope
from app.db.model.query_log import QueryLog
from app.retrieval.search import RetrievalOutcome, Retrieved, retrieve
from app.services import collections as collections_service
from app.services import spaces as spaces_service

logger = logging.getLogger(__name__)

_CACHE_PREFIX = "qa:"


@dataclass(frozen=True, slots=True)
class Citation:
    position: int
    chunk_id: UUID
    document_id: UUID
    filename: str
    page_number: int | None


@dataclass(frozen=True, slots=True)
class SourceView:
    position: int
    chunk_id: UUID
    document_id: UUID
    filename: str
    page_number: int | None
    chunk_index: int
    text: str
    score: float
    dense_rank: int | None
    lexical_rank: int | None
    image_rank: int | None
    cited: bool
    chunk_type: str
    mime_type: str
    storage_key: str
    figure_key: str | None


@dataclass(frozen=True, slots=True)
class QueryResult:
    question: str
    answer: str | None
    refused: bool
    citations: list[Citation]
    sources: list[SourceView]
    model: str | None
    latency_ms: int
    cached: bool
    grounding: float | None = None


def _cache_key(
    collection_id: UUID,
    question: str,
    top_k: int,
    do_generate: bool,
    weights: tuple[float, ...],
    strict: bool = True,
) -> str:
    digest = hashlib.sha256(question.strip().casefold().encode("utf-8")).hexdigest()
    weighting = "/".join(f"{w:g}" for w in weights)
    return (
        f"{_CACHE_PREFIX}{collection_id.hex}:{top_k}:{int(do_generate)}:{int(strict)}:"
        f"{weighting}:{digest}"
    )


async def invalidate_cache(collection_id: UUID) -> int:
    removed = await redis.delete_prefix(f"{_CACHE_PREFIX}{collection_id.hex}:")
    if removed:
        logger.info(
            "query_cache_invalidated",
            extra={"collection_id": str(collection_id), "keys": removed},
        )
    return removed


async def query(
    session: AsyncSession,
    scope: Scope,
    *,
    collection_name: str,
    question: str,
    top_k: int | None = None,
    do_generate: bool = True,
    document_id: UUID | None = None,
    use_cache: bool = True,
    dense_weight: float | None = None,
    lexical_weight: float | None = None,
    image_weight: float | None = None,
    strict: bool = True,
    api_key_id: UUID | None = None,
) -> QueryResult:
    started = time.perf_counter()
    keep = top_k if top_k is not None else settings.top_k_rerank
    weights: tuple[float, ...] = (
        settings.hybrid_dense_weight if dense_weight is None else dense_weight,
        settings.hybrid_lexical_weight if lexical_weight is None else lexical_weight,
    )
    if image_embed.enabled():
        weights += (settings.hybrid_image_weight if image_weight is None else image_weight,)

    collection_id = await collections_service.resolve_collection_id(
        session, scope, name=collection_name
    )

    key = _cache_key(collection_id, question, keep, do_generate, weights, strict)
    if use_cache:
        hit = await redis.get_json(key)
        metrics.query_cache_total.labels(result="hit" if hit is not None else "miss").inc()
        if hit is not None:
            cached = _from_cache(hit, started)
            _record(cached, do_generate)
            return cached
    else:
        metrics.query_cache_total.labels(result="bypass").inc()

    try:
        space = await spaces_service.active_space(
            session, env_id=scope.env_id, collection_id=collection_id
        )

        outcome = await retrieve(
            session,
            env_id=scope.env_id,
            collection_id=collection_id,
            space_id=space.id if space is not None else None,
            question=question,
            top_k=keep,
            document_id=document_id,
            dense_weight=weights[0],
            lexical_weight=weights[1],
            image_weight=weights[2] if len(weights) > 2 else None,
        )

        refusal_reason = _refusal_reason(outcome, strict=strict) if do_generate else None

        answer: generate.Answer | None = None
        if do_generate and refusal_reason is None:
            answer = await generate.answer(
                question,
                [
                    generate.Source(
                        text=item.text, filename=item.filename, page_number=item.page_number
                    )
                    for item in outcome.hits
                ],
            )
    except Exception as exc:
        metrics.query_failures_total.labels(error=type(exc).__name__).inc()
        raise

    if refusal_reason is not None:
        metrics.query_refusals_total.labels(reason=refusal_reason).inc()
        result = QueryResult(
            question=question,
            answer=settings.refusal_text,
            refused=True,
            citations=[],
            sources=[],
            model=None,
            latency_ms=int((time.perf_counter() - started) * 1000),
            cached=False,
            grounding=outcome.grounding,
        )
    else:
        result = _assemble(question, outcome.hits, answer, started, grounding=outcome.grounding)
    _record(result, do_generate)

    await _log_query(
        session,
        scope,
        collection_id=collection_id,
        result=result,
        answer=answer,
        api_key_id=api_key_id,
    )

    if use_cache:
        await redis.set_json(
            key,
            _to_cache(result),
            ttl_seconds=settings.query_cache_ttl_seconds,
        )
    return result


def _refusal_reason(outcome: RetrievalOutcome, *, strict: bool = True) -> str | None:
    if not outcome.hits:
        return "no_sources"
    if (
        strict
        and outcome.grounding is not None
        and outcome.grounding < settings.refusal_score_threshold
    ):
        return "low_grounding"
    return None


def _record(result: QueryResult, do_generate: bool) -> None:
    generated = metrics.flag(do_generate)
    cached = metrics.flag(result.cached)

    metrics.query_total.labels(
        generated=generated, refused=metrics.flag(result.refused), cached=cached
    ).inc()
    metrics.query_duration.labels(generated=generated, cached=cached).observe(
        result.latency_ms / 1000
    )
    metrics.query_results_returned.observe(len(result.sources))
    if result.grounding is not None:
        metrics.query_top_score.observe(result.grounding)
    elif result.sources:
        metrics.query_top_score.observe(result.sources[0].score)


def _assemble(
    question: str,
    retrieved: list[Retrieved],
    answer: generate.Answer | None,
    started: float,
    *,
    grounding: float | None = None,
) -> QueryResult:
    cited_positions = set(answer.cited) if answer is not None else set()

    citations = [
        Citation(
            position=position,
            chunk_id=retrieved[position - 1].chunk_id,
            document_id=retrieved[position - 1].document_id,
            filename=retrieved[position - 1].filename,
            page_number=retrieved[position - 1].page_number,
        )
        for position in sorted(cited_positions)
    ]

    sources = [
        SourceView(
            position=position,
            chunk_id=item.chunk_id,
            document_id=item.document_id,
            filename=item.filename,
            page_number=item.page_number,
            chunk_index=item.chunk_index,
            text=item.text,
            score=item.score,
            dense_rank=item.dense_rank,
            lexical_rank=item.lexical_rank,
            image_rank=item.image_rank,
            cited=position in cited_positions,
            chunk_type=item.chunk_type,
            mime_type=item.mime_type,
            storage_key=item.storage_key,
            figure_key=item.figure_key,
        )
        for position, item in enumerate(retrieved, start=1)
    ]

    return QueryResult(
        question=question,
        answer=answer.text if answer is not None else None,
        refused=answer.refused if answer is not None else False,
        citations=citations,
        sources=sources,
        model=answer.model if answer is not None else None,
        latency_ms=int((time.perf_counter() - started) * 1000),
        cached=False,
        grounding=grounding,
    )


async def _log_query(
    session: AsyncSession,
    scope: Scope,
    *,
    collection_id: UUID,
    result: QueryResult,
    answer: generate.Answer | None,
    api_key_id: UUID | None = None,
) -> None:
    session.add(
        QueryLog(
            org_id=scope.org_id,
            env_id=scope.env_id,
            collection_id=collection_id,
            api_key_id=api_key_id,
            query_text=result.question[:4000],
            result_count=len(result.sources),
            top_score=(
                result.grounding
                if result.grounding is not None
                else (result.sources[0].score if result.sources else None)
            ),
            refused=result.refused,
            generated=answer is not None,
            latency_ms=result.latency_ms,
        )
    )


def _to_cache(result: QueryResult) -> dict:
    payload = asdict(result)
    for citation in payload["citations"]:
        citation["chunk_id"] = str(citation["chunk_id"])
        citation["document_id"] = str(citation["document_id"])
    for source in payload["sources"]:
        source["chunk_id"] = str(source["chunk_id"])
        source["document_id"] = str(source["document_id"])
    return payload


def _from_cache(payload: dict, started: float) -> QueryResult:
    return QueryResult(
        question=payload["question"],
        answer=payload["answer"],
        refused=payload["refused"],
        citations=[
            Citation(
                position=c["position"],
                chunk_id=UUID(c["chunk_id"]),
                document_id=UUID(c["document_id"]),
                filename=c["filename"],
                page_number=c["page_number"],
            )
            for c in payload["citations"]
        ],
        sources=[
            SourceView(
                position=s["position"],
                chunk_id=UUID(s["chunk_id"]),
                document_id=UUID(s["document_id"]),
                filename=s["filename"],
                page_number=s["page_number"],
                chunk_index=s["chunk_index"],
                text=s["text"],
                score=s["score"],
                dense_rank=s["dense_rank"],
                lexical_rank=s["lexical_rank"],
                image_rank=s.get("image_rank"),
                cited=s["cited"],
                chunk_type=s.get("chunk_type", "text"),
                mime_type=s.get("mime_type", ""),
                storage_key=s.get("storage_key", ""),
                figure_key=s.get("figure_key"),
            )
            for s in payload["sources"]
        ],
        model=payload["model"],
        latency_ms=int((time.perf_counter() - started) * 1000),
        cached=True,
        grounding=payload.get("grounding"),
    )
