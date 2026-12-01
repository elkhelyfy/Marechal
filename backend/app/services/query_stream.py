import json
import logging
import time
from collections.abc import AsyncIterator
from dataclasses import asdict
from typing import TYPE_CHECKING
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.ai import generate, image_embed
from app.api.mapping import query_response
from app.clients import redis
from app.core import metrics
from app.core.config import settings
from app.core.scope import Scope
from app.retrieval.search import retrieve
from app.schemas.query import SourceResponse
from app.services import collections as collections_service
from app.services import query as query_service
from app.services import spaces as spaces_service

if TYPE_CHECKING:
    from app.retrieval.search import RetrievalOutcome

logger = logging.getLogger(__name__)


async def query_stream(
    session: AsyncSession,
    scope: Scope,
    *,
    collection_name: str,
    question: str,
    top_k: int | None = None,
    document_id: UUID | None = None,
    dense_weight: float | None = None,
    lexical_weight: float | None = None,
    image_weight: float | None = None,
    strict: bool = True,
    api_key_id: UUID | None = None,
) -> AsyncIterator[dict[str, str]]:
    started = time.perf_counter()
    keep = top_k if top_k is not None else settings.top_k_rerank

    try:
        weights: tuple[float, ...] = (
            settings.hybrid_dense_weight if dense_weight is None else dense_weight,
            settings.hybrid_lexical_weight if lexical_weight is None else lexical_weight,
        )
        if image_embed.enabled():
            weights += (settings.hybrid_image_weight if image_weight is None else image_weight,)

        collection_id = await collections_service.resolve_collection_id(
            session, scope, name=collection_name
        )

        key = query_service._cache_key(collection_id, question, keep, True, weights, strict)
        hit = await redis.get_json(key)
        metrics.query_cache_total.labels(result="hit" if hit is not None else "miss").inc()
    except Exception as exc:
        metrics.query_failures_total.labels(error=type(exc).__name__).inc()
        raise

    if hit is not None:
        cached = query_service._from_cache(hit, started)
        query_service._record(cached, True)
        yield {
            "event": "done",
            "data": json.dumps(query_response(cached).model_dump(mode="json")),
        }
        return

    yield {
        "event": "ready",
        "data": json.dumps({"collection": collection_name, "question": question}),
    }

    try:
        space = await spaces_service.active_space(
            session, env_id=scope.env_id, collection_id=collection_id
        )

        outcome: RetrievalOutcome = await retrieve(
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

        reason = query_service._refusal_reason(outcome, strict=strict)

        if reason is not None:
            refused_result = query_service.QueryResult(
                question=question,
                answer=settings.refusal_text,
                refused=True,
                citations=[],
                sources=[],
                model=None,
                latency_ms=int((time.perf_counter() - started) * 1000),
                cached=False,
            )
            metrics.query_refusals_total.labels(reason=reason).inc()
            query_service._record(refused_result, True)
            await query_service._log_query(
                session,
                scope,
                collection_id=collection_id,
                result=refused_result,
                answer=None,
                api_key_id=api_key_id,
            )
            await redis.set_json(
                key,
                query_service._to_cache(refused_result),
                ttl_seconds=settings.query_cache_ttl_seconds,
            )
            yield {
                "event": "done",
                "data": json.dumps(query_response(refused_result).model_dump(mode="json")),
            }
            return

        views = [
            query_service.SourceView(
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
                cited=False,
                chunk_type=item.chunk_type,
                mime_type=item.mime_type,
                storage_key=item.storage_key,
                figure_key=item.figure_key,
            )
            for position, item in enumerate(outcome.hits, start=1)
        ]
        yield {
            "event": "sources",
            "data": json.dumps(
                {
                    "sources": [
                        SourceResponse(**asdict(view)).model_dump(mode="json") for view in views
                    ]
                }
            ),
        }

        answer: generate.Answer | None = None
        async for kind, part in generate.stream_answer(
            question,
            [
                generate.Source(
                    text=item.text, filename=item.filename, page_number=item.page_number
                )
                for item in outcome.hits
            ],
        ):
            if kind == "final":
                answer = part
            else:
                yield {"event": "delta", "data": json.dumps({"text": part})}

        result = query_service._assemble(question, outcome.hits, answer, started)
        query_service._record(result, True)
        await query_service._log_query(
            session,
            scope,
            collection_id=collection_id,
            result=result,
            answer=answer,
            api_key_id=api_key_id,
        )
        await redis.set_json(
            key,
            query_service._to_cache(result),
            ttl_seconds=settings.query_cache_ttl_seconds,
        )
        yield {
            "event": "done",
            "data": json.dumps(query_response(result).model_dump(mode="json")),
        }
    except Exception as exc:
        metrics.query_failures_total.labels(error=type(exc).__name__).inc()
        logger.warning(
            "query_stream_error",
            extra={
                "error": type(exc).__name__,
                "code": getattr(exc, "code", "upstream_error"),
                "detail": str(exc)[:500],
            },
        )
        yield {
            "event": "error",
            "data": json.dumps(
                {
                    "code": getattr(exc, "code", "upstream_error"),
                    "message": str(exc)[:500],
                }
            ),
        }
