import asyncio
import json
import logging
from collections.abc import AsyncIterator
from typing import Any
from uuid import UUID

from app.clients import redis
from app.events.publish import channel_for

logger = logging.getLogger(__name__)

_POLL_SECONDS = 1.0

_HEARTBEAT_SECONDS = 15.0


async def document_events(env_id: UUID) -> AsyncIterator[dict[str, Any]]:
    pubsub = await redis.subscribe(channel_for(env_id))
    last_beat = asyncio.get_running_loop().time()

    try:
        yield {"event": "ready", "data": json.dumps({"env_id": str(env_id)})}

        while True:
            message = await pubsub.get_message(
                ignore_subscribe_messages=True, timeout=_POLL_SECONDS
            )
            now = asyncio.get_running_loop().time()

            if message is not None and message.get("type") == "message":
                payload = message.get("data")
                if isinstance(payload, bytes | bytearray):
                    payload = payload.decode("utf-8", errors="replace")
                if isinstance(payload, str) and payload:
                    yield {"event": "ingest", "data": payload}
                    last_beat = now
                    continue

            if now - last_beat >= _HEARTBEAT_SECONDS:
                last_beat = now
                yield {"comment": "keep-alive"}
    except asyncio.CancelledError:
        raise
    finally:
        try:
            await pubsub.aclose()
        except Exception as exc:
            logger.warning(
                "sse_unsubscribe_failed",
                extra={"env_id": str(env_id), "error": f"{type(exc).__name__}: {exc}"},
            )
