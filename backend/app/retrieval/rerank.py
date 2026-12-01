import logging

from app.ai import provider
from app.core import metrics
from app.core.config import settings
from app.core.exceptions import UpstreamError

logger = logging.getLogger(__name__)

_RERANK_PATH = "/rerank"

_MAX_PASSAGE_CHARS = 2400


def _order_from_results(results: list, *, count: int, keep: int) -> list[int]:
    order: list[int] = []
    seen: set[int] = set()
    for entry in results:
        index = entry.get("index") if isinstance(entry, dict) else None
        if not isinstance(index, int) or isinstance(index, bool):
            continue
        if not 0 <= index < count or index in seen:
            continue
        seen.add(index)
        order.append(index)
        if len(order) == keep:
            break
    return order


def _top_relevance(results: list, *, winner: int) -> float | None:
    for entry in results:
        if not isinstance(entry, dict):
            continue
        index = entry.get("index")
        if not isinstance(index, int) or isinstance(index, bool) or index != winner:
            continue
        score = entry.get("relevance_score")
        if isinstance(score, (int, float)) and not isinstance(score, bool):
            return float(score)
        return None
    return None


async def rerank(
    question: str, passages: list[str], *, keep: int
) -> tuple[list[int], float | None]:
    limit = min(keep, len(passages))
    identity = list(range(limit))

    if not settings.rerank_enabled or limit == 0 or len(passages) <= keep:
        return identity, None

    documents = [passage.strip()[:_MAX_PASSAGE_CHARS] for passage in passages]
    backend, model = provider.resolve(settings.model_rerank)

    try:
        body = await backend.post(
            _RERANK_PATH,
            {
                "model": model,
                "query": question,
                "documents": documents,
                "top_n": keep,
            },
        )
    except UpstreamError as exc:
        logger.warning(
            "rerank_unavailable",
            extra={"model": model, "error": f"{type(exc).__name__}: {exc}"},
        )
        return identity, None

    results = body.get("results")
    if not isinstance(results, list) or not results:
        logger.warning("rerank_no_results", extra={"model": model})
        return identity, None

    order = _order_from_results(results, count=len(passages), keep=keep)
    if not order:
        logger.warning("rerank_unusable_results", extra={"model": model})
        return identity, None

    top_score = _top_relevance(results, winner=order[0])

    displaced = sum(1 for position, index in enumerate(order) if position != index)
    metrics.rerank_displaced.observe(displaced)

    logger.info(
        "reranked",
        extra={
            "model": model,
            "candidates": len(passages),
            "kept": len(order),
            "displaced": displaced,
            "top_score": top_score,
        },
    )
    return order, top_score
