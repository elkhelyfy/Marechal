from __future__ import annotations

import base64
import hashlib
import logging
from typing import Any, Final

from app.ai import provider
from app.clients import redis, s3
from app.core import metrics
from app.core.config import settings
from app.core.exceptions import UpstreamError

logger = logging.getLogger(__name__)

_EMBED_PATH = "/embed"

_DOCUMENT: Final[str] = "search_document"
_QUERY: Final[str] = "search_query"

_MEDIA_TYPES: Final[dict[str, str]] = {
    "png": "image/png",
    "jpg": "image/jpeg",
    "jpeg": "image/jpeg",
    "webp": "image/webp",
    "gif": "image/gif",
}

_MAX_IMAGE_BYTES: Final[int] = 5_000_000


def enabled() -> bool:
    return settings.image_search_enabled


def _media_type(key: str) -> str:
    _, _, extension = key.rpartition(".")
    return _MEDIA_TYPES.get(extension.casefold(), "image/png")


def _cache_key(kind: str, identity: str) -> str:
    return f"img:{kind}:{settings.model_image_embed}:{settings.image_embed_dims}:{identity}"


async def _post(inputs: list[dict[str, Any]], *, input_type: str) -> list[list[float]]:
    body = await provider.cohere.post(
        _EMBED_PATH,
        {
            "model": settings.model_image_embed,
            "input_type": input_type,
            "embedding_types": ["float"],
            "output_dimension": settings.image_embed_dims,
            "inputs": inputs,
        },
    )

    embeddings = body.get("embeddings")
    if not isinstance(embeddings, dict):
        raise UpstreamError("cohere returned no embeddings object")

    vectors = embeddings.get("float")
    if not isinstance(vectors, list) or len(vectors) != len(inputs):
        raise UpstreamError(
            f"expected {len(inputs)} embeddings, got "
            f"{len(vectors) if isinstance(vectors, list) else 'none'}"
        )

    out: list[list[float]] = []
    for vector in vectors:
        if not isinstance(vector, list) or not vector:
            raise UpstreamError("cohere returned a malformed embedding")
        if len(vector) != settings.image_embed_dims:
            raise UpstreamError(
                f"{settings.model_image_embed} returned {len(vector)} dimensions but "
                f"IMAGE_EMBED_DIMS is {settings.image_embed_dims} — embed-v4.0 accepts "
                "256, 512, 1024 or 1536; set the setting to a width the model serves"
            )
        out.append([float(x) for x in vector])
    return out


async def embed_figures(keys: list[str]) -> dict[str, list[float]]:
    if not enabled() or not keys:
        return {}

    unique = list(dict.fromkeys(keys))
    cached = await redis.get_vectors([_cache_key("fig", key) for key in unique])

    out: dict[str, list[float]] = {}
    misses: list[str] = []
    for key, hit in zip(unique, cached, strict=True):
        if hit is None:
            misses.append(key)
        else:
            out[key] = hit

    metrics.image_embed_total.labels(result="cache_hit").inc(len(out))

    pending: list[tuple[str, dict[str, Any]]] = []
    for key in misses:
        try:
            data = await s3.get_bytes(key)
        except Exception as exc:
            metrics.image_embed_total.labels(result="unreadable").inc()
            logger.warning(
                "image_embed_crop_unreadable",
                extra={"key": key, "error": f"{type(exc).__name__}: {exc}"},
            )
            continue

        if len(data) > _MAX_IMAGE_BYTES:
            metrics.image_embed_total.labels(result="oversize").inc()
            logger.warning(
                "image_embed_crop_oversize",
                extra={"key": key, "bytes": len(data), "limit": _MAX_IMAGE_BYTES},
            )
            continue

        encoded = base64.b64encode(data).decode("ascii")
        pending.append(
            (
                key,
                {
                    "content": [
                        {"type": "image", "image": f"data:{_media_type(key)};base64,{encoded}"}
                    ]
                },
            )
        )

    fresh: dict[str, list[float]] = {}
    batch_size = settings.image_embed_batch_size
    for start in range(0, len(pending), batch_size):
        batch = pending[start : start + batch_size]
        try:
            vectors = await _post([payload for _, payload in batch], input_type=_DOCUMENT)
        except Exception as exc:
            metrics.image_embed_total.labels(result="failed").inc(len(batch))
            logger.warning(
                "image_embed_batch_failed",
                extra={
                    "figures": len(batch),
                    "model": settings.model_image_embed,
                    "error": f"{type(exc).__name__}: {exc}",
                },
            )
            continue
        for (key, _), vector in zip(batch, vectors, strict=True):
            fresh[key] = vector

    if fresh:
        metrics.image_embed_total.labels(result="computed").inc(len(fresh))
        await redis.set_vectors(
            {_cache_key("fig", key): vector for key, vector in fresh.items()},
            ttl_seconds=settings.image_embed_cache_ttl_seconds,
        )

    out.update(fresh)
    logger.info(
        "image_embedded",
        extra={
            "model": settings.model_image_embed,
            "requested": len(unique),
            "from_cache": len(unique) - len(misses),
            "computed": len(fresh),
            "lost": len(unique) - len(out),
        },
    )
    return out


async def embed_query(text: str) -> list[float]:
    stripped = text.strip()
    key = _cache_key("qry", hashlib.sha256(stripped.encode("utf-8")).hexdigest())

    hit = await redis.get_vector(key)
    if hit is not None:
        return hit

    vectors = await _post([{"content": [{"type": "text", "text": stripped}]}], input_type=_QUERY)
    await redis.set_vector(key, vectors[0], ttl_seconds=settings.image_embed_cache_ttl_seconds)
    return vectors[0]


async def verify_model() -> None:
    if not enabled():
        return

    vector = await embed_query("ok")
    logger.info(
        "image_embed_model_verified",
        extra={
            "model": settings.model_image_embed,
            "provider": provider.cohere.name,
            "dims": len(vector),
        },
    )
