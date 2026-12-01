from __future__ import annotations

import logging
from dataclasses import dataclass
from uuid import UUID

from app.ai import image_embed
from app.clients import qdrant
from app.core.config import settings

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class Figure:
    chunk_id: UUID
    figure_key: str
    chunk_index: int
    page_number: int | None


async def store(
    figures: list[Figure],
    *,
    space_id: UUID,
    org_id: UUID,
    env_id: UUID,
    collection_id: UUID,
    document_id: UUID,
) -> int:
    if not image_embed.enabled() or not figures:
        return 0

    vectors = await image_embed.embed_figures([f.figure_key for f in figures])
    if not vectors:
        logger.warning(
            "figure_vectors_none",
            extra={"document_id": str(document_id), "figures": len(figures)},
        )
        return 0

    landed = [f for f in figures if f.figure_key in vectors]

    try:
        await qdrant.ensure_image_collection(space_id, dims=settings.image_embed_dims)
        await qdrant.upsert_images(
            space_id,
            chunk_ids=[f.chunk_id for f in landed],
            vectors=[vectors[f.figure_key] for f in landed],
            payloads=[
                {
                    "document_id": str(document_id),
                    "collection_id": str(collection_id),
                    "env_id": str(env_id),
                    "org_id": str(org_id),
                    "chunk_index": f.chunk_index,
                    "page_number": f.page_number,
                    "chunk_type": "image_caption",
                    "figure_key": f.figure_key,
                }
                for f in landed
            ],
        )
    except Exception as exc:
        logger.warning(
            "figure_vectors_upsert_failed",
            extra={
                "document_id": str(document_id),
                "space_id": str(space_id),
                "figures": len(landed),
                "error": f"{type(exc).__name__}: {exc}",
            },
        )
        return 0

    logger.info(
        "figure_vectors_stored",
        extra={
            "document_id": str(document_id),
            "space_id": str(space_id),
            "stored": len(landed),
            "lost": len(figures) - len(landed),
            "model": settings.model_image_embed,
            "dims": settings.image_embed_dims,
        },
    )
    return len(landed)
