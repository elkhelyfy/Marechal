import logging
from typing import Any
from uuid import UUID

from httpx import HTTPError
from meilisearch_python_sdk import AsyncClient
from meilisearch_python_sdk.errors import MeilisearchError

from app.core.config import settings

logger = logging.getLogger(__name__)

client = AsyncClient(
    url=settings.meilisearch_url,
    api_key=settings.meilisearch_api_key or None,
    timeout=30,
)

_MEILI_ERRORS = (MeilisearchError, HTTPError)

_configured: set[str] = set()

_MATCHING_STRATEGY = "frequency"


def index_uid(collection_id: UUID) -> str:
    return f"chunks_{collection_id.hex}"


async def ping() -> None:
    await client.health()


async def close() -> None:
    await client.aclose()


_FILTERABLE_ATTRIBUTES = [
    "document_id",
    "env_id",
    "collection_id",
    "chunk_type",
    "mime_type",
]

_SEARCHABLE_ATTRIBUTES = ["text", "contextual_header"]


async def ensure_index(collection_id: UUID) -> None:
    uid = index_uid(collection_id)
    if uid in _configured:
        return

    index = await client.get_or_create_index(uid, primary_key="id")
    await index.update_filterable_attributes(_FILTERABLE_ATTRIBUTES)
    await index.update_searchable_attributes(_SEARCHABLE_ATTRIBUTES)
    _configured.add(uid)
    logger.info("meili_index_ready", extra={"index": uid})


async def drop_index(collection_id: UUID) -> None:
    uid = index_uid(collection_id)
    await client.delete_index_if_exists(uid)
    _configured.discard(uid)


async def index_chunks(collection_id: UUID, documents: list[dict[str, Any]]) -> None:
    if not documents:
        return
    index = client.index(index_uid(collection_id))
    task = await index.add_documents(documents)
    await client.wait_for_task(task.task_uid, timeout_in_ms=120_000)


async def delete_document(collection_id: UUID, document_id: UUID) -> None:
    try:
        index = client.index(index_uid(collection_id))
        task = await index.delete_documents_by_filter(f'document_id = "{document_id}"')
        await client.wait_for_task(task.task_uid, timeout_in_ms=120_000)
    except _MEILI_ERRORS as exc:
        logger.info(
            "meili_delete_skipped",
            extra={"collection_id": str(collection_id), "error": str(exc)},
        )


async def search(
    collection_id: UUID,
    *,
    query: str,
    limit: int,
    document_id: UUID | None = None,
) -> list[tuple[UUID, float]]:
    if not settings.meili_enabled:
        return []

    try:
        index = client.index(index_uid(collection_id))
        result = await index.search(
            query,
            limit=limit,
            filter=f'document_id = "{document_id}"' if document_id is not None else None,
            attributes_to_retrieve=["id"],
            show_ranking_score=True,
            matching_strategy=_MATCHING_STRATEGY,
        )
    except _MEILI_ERRORS as exc:
        logger.warning(
            "meili_search_failed",
            extra={"collection_id": str(collection_id), "error": str(exc)},
        )
        return []

    hits: list[tuple[UUID, float]] = []
    for hit in result.hits:
        raw_id = hit.get("id")
        if raw_id is None:
            continue
        try:
            hits.append((UUID(str(raw_id)), float(hit.get("_rankingScore") or 0.0)))
        except ValueError:
            logger.warning("meili_hit_bad_id", extra={"id": str(raw_id)})
    return hits


def _filter_value(value: str) -> str:
    return value.replace("\\", "\\\\").replace('"', '\\"')


async def search_documents(
    collection_id: UUID,
    *,
    query: str,
    limit: int,
    document_id: UUID | None = None,
    chunk_type: str | None = None,
    mime_type: str | None = None,
    facets: bool = False,
) -> dict[str, Any]:
    if not settings.meili_enabled:
        empty: dict[str, Any] = {"hits": [], "estimatedTotalHits": 0}
        if facets:
            empty["facetDistribution"] = {}
        return empty

    clauses = [
        f'document_id = "{document_id}"' if document_id is not None else None,
        f'chunk_type = "{_filter_value(chunk_type)}"' if chunk_type is not None else None,
        f'mime_type = "{_filter_value(mime_type)}"' if mime_type is not None else None,
    ]
    filter_expr = " AND ".join(c for c in clauses if c is not None) or None

    try:
        index = client.index(index_uid(collection_id))
        try:
            result = await index.search(
                query,
                limit=limit,
                filter=filter_expr,
                facets=["chunk_type", "mime_type"] if facets else None,
                attributes_to_retrieve=[
                    "id",
                    "text",
                    "contextual_header",
                    "chunk_type",
                    "document_id",
                    "collection_id",
                    "env_id",
                    "filename",
                    "page_number",
                    "chunk_index",
                    "mime_type",
                ],
                attributes_to_highlight=["text", "contextual_header"],
                highlight_pre_tag="<em>",
                highlight_post_tag="</em>",
                show_ranking_score=True,
                matching_strategy=_MATCHING_STRATEGY,
            )
        except _MEILI_ERRORS as exc:
            if not facets:
                raise
            logger.info(
                "meili_facets_unavailable_retrying_without",
                extra={"collection_id": str(collection_id), "error": str(exc)},
            )
            result = await index.search(
                query,
                limit=limit,
                filter=filter_expr,
                attributes_to_retrieve=[
                    "id",
                    "text",
                    "contextual_header",
                    "chunk_type",
                    "document_id",
                    "collection_id",
                    "env_id",
                    "filename",
                    "page_number",
                    "chunk_index",
                    "mime_type",
                ],
                attributes_to_highlight=["text", "contextual_header"],
                highlight_pre_tag="<em>",
                highlight_post_tag="</em>",
                show_ranking_score=True,
                matching_strategy=_MATCHING_STRATEGY,
            )
    except _MEILI_ERRORS as exc:
        logger.warning(
            "meili_search_documents_failed",
            extra={"collection_id": str(collection_id), "error": str(exc)},
        )
        degraded = {"hits": [], "estimatedTotalHits": 0}
        if facets:
            degraded["facetDistribution"] = {}
        return degraded

    payload: dict[str, Any] = {
        "hits": list(result.hits),
        "estimatedTotalHits": (
            result.estimated_total_hits
            if result.estimated_total_hits is not None
            else len(result.hits)
        ),
    }
    if facets:
        payload["facetDistribution"] = dict(result.facet_distribution or {})
    return payload
