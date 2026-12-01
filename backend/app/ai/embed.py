import hashlib
import logging

from app.ai import provider
from app.clients import redis
from app.core import metrics
from app.core.config import settings
from app.core.exceptions import UpstreamError

logger = logging.getLogger(__name__)

_EMBED_PATH = "/embeddings"


def _binding() -> tuple[provider.Provider, str]:
    return provider.resolve(settings.model_embed)


def _cache_key(model: str, text: str) -> str:
    digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
    return f"emb:{model}:{digest}"


async def _fetch(texts: list[str]) -> list[list[float]]:
    backend, model = _binding()
    body = await backend.post(
        _EMBED_PATH,
        {
            "model": model,
            "input": texts,
            "dimensions": settings.embed_dims,
        },
    )

    data = body.get("data")
    if not isinstance(data, list) or len(data) != len(texts):
        raise UpstreamError(
            f"expected {len(texts)} embeddings, got "
            f"{len(data) if isinstance(data, list) else 'none'}"
        )

    ordered = sorted(data, key=lambda item: item.get("index", 0))
    vectors: list[list[float]] = []
    for item in ordered:
        vector = item.get("embedding")
        if not isinstance(vector, list) or not vector:
            raise UpstreamError("the model provider returned a malformed embedding")
        if len(vector) != settings.embed_dims:
            raise UpstreamError(
                f"{model} returned {len(vector)} dimensions but "
                f"EMBED_DIMS is {settings.embed_dims} — fix the setting to match the model"
            )
        vectors.append([float(x) for x in vector])
    return vectors


async def embed_texts(texts: list[str]) -> list[list[float]]:
    if not texts:
        return []

    _, model = _binding()
    keys = [_cache_key(model, text) for text in texts]
    cached = await redis.get_vectors(keys)

    misses: dict[str, str] = {}
    for text, key, hit in zip(texts, keys, cached, strict=True):
        if hit is None and text not in misses:
            misses[text] = key

    hit_count = sum(1 for hit in cached if hit is not None)
    metrics.embed_texts_total.labels(result="cache_hit").inc(hit_count)
    metrics.embed_texts_total.labels(result="computed").inc(len(texts) - hit_count)

    fresh: dict[str, list[float]] = {}
    if misses:
        pending = list(misses)
        batch_size = settings.embed_batch_size
        for start in range(0, len(pending), batch_size):
            batch = pending[start : start + batch_size]
            for text, vector in zip(batch, await _fetch(batch), strict=True):
                fresh[text] = vector

        await redis.set_vectors(
            {misses[text]: vector for text, vector in fresh.items()},
            ttl_seconds=settings.embed_cache_ttl_seconds,
        )
        logger.info(
            "embedded",
            extra={
                "model": model,
                "requested": len(texts),
                "from_cache": len(texts) - len(pending),
                "computed": len(pending),
            },
        )

    out: list[list[float]] = []
    for text, hit in zip(texts, cached, strict=True):
        vector = hit if hit is not None else fresh.get(text)
        if vector is None:
            raise UpstreamError("internal: an embedding went missing between fetch and assembly")
        out.append(vector)
    return out


async def embed_query(text: str) -> list[float]:
    vectors = await embed_texts([text])
    return vectors[0]


async def verify_model() -> None:
    backend, model = _binding()
    vector = (await _fetch(["ok"]))[0]
    if len(vector) != settings.embed_dims:
        raise UpstreamError(
            f"{model} returned {len(vector)} dimensions but "
            f"EMBED_DIMS is {settings.embed_dims}. Set EMBED_DIMS to match, and "
            f"re-index — vectors already stored at the old width are unreadable."
        )
    logger.info(
        "embed_model_verified",
        extra={"model": model, "provider": backend.name, "dims": len(vector)},
    )
