from __future__ import annotations

import logging
from dataclasses import replace
from io import BytesIO
from uuid import UUID

from app.clients import s3
from app.pipeline.parse import ParsedBlock

logger = logging.getLogger(__name__)

_EXTENSIONS: dict[str, str] = {
    "image/png": "png",
    "image/jpeg": "jpg",
    "image/webp": "webp",
    "image/gif": "gif",
}


def _key(env_id: UUID, document_id: UUID, ordinal: int, media_type: str) -> str:
    extension = _EXTENSIONS.get(media_type, "png")
    return f"figures/{env_id}/{document_id}/{ordinal:04d}.{extension}"


async def store(blocks: list[ParsedBlock], *, env_id: UUID, document_id: UUID) -> list[ParsedBlock]:
    out: list[ParsedBlock] = []
    stored = 0
    failed = 0
    ordinal = 0

    for block in blocks:
        if block.kind != "image" or block.image is None:
            out.append(block)
            continue

        ordinal += 1
        key = _key(env_id, document_id, ordinal, block.image_media_type)
        try:
            await s3.put_stream(key, BytesIO(block.image), content_type=block.image_media_type)
        except Exception as exc:
            failed += 1
            logger.warning(
                "figure_store_failed",
                extra={
                    "document_id": str(document_id),
                    "key": key,
                    "error": f"{type(exc).__name__}: {exc}",
                },
            )
            out.append(replace(block, image=None))
            continue

        stored += 1
        out.append(replace(block, figure_key=key, image=None))

    if stored or failed:
        logger.info(
            "figures_stored",
            extra={"document_id": str(document_id), "stored": stored, "failed": failed},
        )
    return out


async def discard(keys: set[str]) -> int:
    deleted = 0
    for key in keys:
        try:
            await s3.delete(key)
        except Exception as exc:
            logger.warning(
                "figure_discard_failed",
                extra={"key": key, "error": f"{type(exc).__name__}: {exc}"},
            )
            continue
        deleted += 1
    return deleted
