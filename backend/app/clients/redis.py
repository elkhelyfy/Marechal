import json
import logging
from array import array
from typing import Any

from arq import create_pool
from arq.connections import ArqRedis, RedisSettings
from redis.asyncio import Redis
from redis.exceptions import RedisError

from app.core.config import settings

logger = logging.getLogger(__name__)

client: Redis = Redis.from_url(
    settings.redis_url,
    decode_responses=False,
    socket_connect_timeout=5,
    socket_timeout=5,
    health_check_interval=30,
)

_arq_pool: ArqRedis | None = None


async def ping() -> None:
    await client.ping()


async def arq_pool() -> ArqRedis:
    global _arq_pool
    if _arq_pool is None:
        _arq_pool = await create_pool(RedisSettings.from_dsn(settings.redis_url))
    return _arq_pool


async def close() -> None:
    global _arq_pool
    await client.aclose()
    if _arq_pool is not None:
        await _arq_pool.aclose()
        _arq_pool = None


async def _safe(coro: Any, *, op: str) -> Any:
    try:
        return await coro
    except RedisError as exc:
        logger.warning("redis_%s_failed", op, extra={"error": str(exc)})
        return None


async def get_json(key: str) -> Any | None:
    raw = await _safe(client.get(key), op="get")
    if raw is None:
        return None
    try:
        return json.loads(raw)
    except ValueError, TypeError:
        logger.warning("redis_cache_undecodable", extra={"key": key})
        return None


async def set_json(key: str, value: Any, *, ttl_seconds: int) -> None:
    if ttl_seconds <= 0:
        return
    await _safe(client.set(key, json.dumps(value).encode(), ex=ttl_seconds), op="set")


async def get_vector(key: str) -> list[float] | None:
    raw = await _safe(client.get(key), op="get_vector")
    if raw is None:
        return None
    buffer = array("f")
    try:
        buffer.frombytes(raw)
    except ValueError, TypeError:
        logger.warning("redis_vector_malformed", extra={"key": key})
        return None
    return buffer.tolist()


async def set_vector(key: str, vector: list[float], *, ttl_seconds: int) -> None:
    if ttl_seconds <= 0:
        return
    await _safe(client.set(key, array("f", vector).tobytes(), ex=ttl_seconds), op="set_vector")


async def get_vectors(keys: list[str]) -> list[list[float] | None]:
    if not keys:
        return []
    raws = await _safe(client.mget(keys), op="mget_vectors")
    if raws is None:
        return [None] * len(keys)

    out: list[list[float] | None] = []
    for raw in raws:
        if raw is None:
            out.append(None)
            continue
        buffer = array("f")
        try:
            buffer.frombytes(raw)
        except ValueError, TypeError:
            out.append(None)
        else:
            out.append(buffer.tolist())
    return out


async def set_vectors(pairs: dict[str, list[float]], *, ttl_seconds: int) -> None:
    if ttl_seconds <= 0 or not pairs:
        return
    try:
        async with client.pipeline(transaction=False) as pipe:
            for key, vector in pairs.items():
                pipe.set(key, array("f", vector).tobytes(), ex=ttl_seconds)
            await pipe.execute()
    except RedisError as exc:
        logger.warning("redis_set_vectors_failed", extra={"error": str(exc)})


async def delete_prefix(prefix: str) -> int:
    removed = 0
    try:
        batch: list[bytes] = []
        async for key in client.scan_iter(match=f"{prefix}*", count=500):
            batch.append(key)
            if len(batch) >= 500:
                removed += await client.delete(*batch)
                batch.clear()
        if batch:
            removed += await client.delete(*batch)
    except RedisError as exc:
        logger.warning("redis_delete_prefix_failed", extra={"error": str(exc)})
    return removed


async def publish(channel: str, payload: dict[str, Any]) -> None:
    await _safe(client.publish(channel, json.dumps(payload).encode("utf-8")), op="publish")


async def subscribe(channel: str) -> Any:
    pubsub = client.pubsub(ignore_subscribe_messages=True)
    await pubsub.subscribe(channel)
    return pubsub
