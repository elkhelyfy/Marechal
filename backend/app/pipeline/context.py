import asyncio
import logging
from dataclasses import replace

from app.ai import contextualize
from app.core import metrics
from app.core.config import settings
from app.pipeline.chunk import TextChunk

logger = logging.getLogger(__name__)

_GLOBAL_CONCURRENCY = asyncio.Semaphore(4)

_EXCERPT_CHARS = 1800


def _document_excerpt(blocks: list) -> str:
    parts: list[str] = []
    total = 0
    for block in blocks:
        text = block.text.strip()
        if not text or block.kind == "image":
            continue
        parts.append(text)
        total += len(text)
        if total >= _EXCERPT_CHARS:
            break
    return "\n\n".join(parts)[:_EXCERPT_CHARS]


async def enrich(
    chunks: list[TextChunk],
    *,
    filename: str,
    blocks: list,
) -> list[TextChunk]:
    if not settings.contextual_enabled or not chunks:
        return chunks

    excerpt = _document_excerpt(blocks)

    targets = chunks[: settings.contextual_max_per_document]
    cap_skipped = len(chunks) - len(targets)

    semaphore = _GLOBAL_CONCURRENCY

    async def _situate(chunk: TextChunk) -> str | None:
        async with semaphore:
            return await contextualize.situate(
                filename=filename,
                excerpt=excerpt,
                heading_path=chunk.contextual_header,
                chunk_text=chunk.text,
            )

    contexts = await asyncio.gather(*(_situate(chunk) for chunk in targets))

    enriched = 0
    failed = 0
    updated: dict[int, str] = {}
    for index, context in enumerate(contexts):
        if context is None:
            failed += 1
            metrics.contextual_chunks_total.labels(result="failed").inc()
            continue
        updated[index] = context
        enriched += 1
        metrics.contextual_chunks_total.labels(result="enriched").inc()
    for _ in range(cap_skipped):
        metrics.contextual_chunks_total.labels(result="cap").inc()

    logger.info(
        "contextual_enriched",
        extra={
            "file": filename,
            "chunks": len(chunks),
            "enriched": enriched,
            "cap_skipped": cap_skipped,
            "failed": failed,
            "model": settings.model_contextual or settings.model_generate,
        },
    )

    if not updated:
        return chunks
    return [
        replace(chunk, contextual_header=updated[index]) if index in updated else chunk
        for index, chunk in enumerate(chunks)
    ]
