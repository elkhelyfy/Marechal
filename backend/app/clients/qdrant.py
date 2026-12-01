import logging
from typing import Any
from uuid import UUID

from qdrant_client import AsyncQdrantClient
from qdrant_client.http.exceptions import UnexpectedResponse
from qdrant_client.models import (
    Distance,
    FieldCondition,
    Filter,
    MatchValue,
    PointStruct,
    VectorParams,
)

from app.core.config import settings

logger = logging.getLogger(__name__)

client = AsyncQdrantClient(
    url=settings.qdrant_url,
    api_key=settings.qdrant_api_key or None,
    timeout=30,
)


def collection_name(space_id: UUID) -> str:
    return f"space_{space_id.hex}"


def image_collection_name(space_id: UUID) -> str:
    return f"space_{space_id.hex}_img"


async def ping() -> None:
    await client.get_collections()


async def close() -> None:
    await client.close()


async def _ensure(name: str, *, dims: int, kind: str) -> None:
    if await client.collection_exists(name):
        await _check_width(name, dims=dims, kind=kind)
        return
    try:
        await client.create_collection(
            collection_name=name,
            vectors_config=VectorParams(size=dims, distance=Distance.COSINE),
        )
    except (UnexpectedResponse, ValueError) as exc:
        if not await client.collection_exists(name):
            raise
        logger.info("qdrant_collection_create_raced", extra={"collection": name})
        del exc
    logger.info("qdrant_collection_ready", extra={"collection": name, "dims": dims, "kind": kind})


async def _check_width(name: str, *, dims: int, kind: str) -> None:
    try:
        info = await client.get_collection(name)
    except UnexpectedResponse:
        return

    params = getattr(getattr(info.config, "params", None), "vectors", None)
    existing = getattr(params, "size", None)
    if existing is None or existing == dims:
        return

    raise ValueError(
        f"qdrant collection {name!r} holds {existing}-wide {kind} vectors but the "
        f"configured width is {dims}. Vectors already stored at the old width are "
        f"unreadable at the new one — either set the width back, or drop this "
        f"collection and re-index the documents that fed it."
    )


async def ensure_collection(space_id: UUID, *, dims: int) -> None:
    await _ensure(collection_name(space_id), dims=dims, kind="text")


async def ensure_image_collection(space_id: UUID, *, dims: int) -> None:
    await _ensure(image_collection_name(space_id), dims=dims, kind="image")


async def drop_collection(space_id: UUID) -> None:
    await client.delete_collection(collection_name(space_id))
    await _drop_if_present(image_collection_name(space_id))


async def _drop_if_present(name: str) -> None:
    try:
        await client.delete_collection(name)
    except UnexpectedResponse as exc:
        if exc.status_code == 404:
            return
        raise


async def _upsert(
    name: str,
    *,
    chunk_ids: list[UUID],
    vectors: list[list[float]],
    payloads: list[dict[str, Any]],
) -> None:
    if not (len(chunk_ids) == len(vectors) == len(payloads)):
        raise ValueError(
            "chunk_ids, vectors and payloads must align: "
            f"got {len(chunk_ids)}, {len(vectors)}, {len(payloads)}"
        )
    if not chunk_ids:
        return

    await client.upsert(
        collection_name=name,
        points=[
            PointStruct(id=str(chunk_id), vector=vector, payload=payload)
            for chunk_id, vector, payload in zip(chunk_ids, vectors, payloads, strict=True)
        ],
        wait=True,
    )


async def upsert_chunks(
    space_id: UUID,
    *,
    chunk_ids: list[UUID],
    vectors: list[list[float]],
    payloads: list[dict[str, Any]],
) -> None:
    await _upsert(
        collection_name(space_id), chunk_ids=chunk_ids, vectors=vectors, payloads=payloads
    )


async def upsert_images(
    space_id: UUID,
    *,
    chunk_ids: list[UUID],
    vectors: list[list[float]],
    payloads: list[dict[str, Any]],
) -> None:
    await _upsert(
        image_collection_name(space_id), chunk_ids=chunk_ids, vectors=vectors, payloads=payloads
    )


async def _search(
    name: str,
    *,
    vector: list[float],
    limit: int,
    document_id: UUID | None,
) -> list[tuple[UUID, float]]:
    query_filter = None
    if document_id is not None:
        query_filter = Filter(
            must=[FieldCondition(key="document_id", match=MatchValue(value=str(document_id)))]
        )

    try:
        response = await client.query_points(
            collection_name=name,
            query=vector,
            limit=limit,
            query_filter=query_filter,
            with_payload=False,
        )
    except UnexpectedResponse as exc:
        if exc.status_code == 404:
            logger.info("qdrant_collection_absent", extra={"collection": name})
            return []
        raise

    return [(UUID(str(point.id)), point.score) for point in response.points]


async def search(
    space_id: UUID,
    *,
    vector: list[float],
    limit: int,
    document_id: UUID | None = None,
) -> list[tuple[UUID, float]]:
    return await _search(
        collection_name(space_id), vector=vector, limit=limit, document_id=document_id
    )


async def search_images(
    space_id: UUID,
    *,
    vector: list[float],
    limit: int,
    document_id: UUID | None = None,
) -> list[tuple[UUID, float]]:
    return await _search(
        image_collection_name(space_id), vector=vector, limit=limit, document_id=document_id
    )


async def _delete_document(name: str, document_id: UUID) -> None:
    try:
        await client.delete(
            collection_name=name,
            points_selector=Filter(
                must=[FieldCondition(key="document_id", match=MatchValue(value=str(document_id)))]
            ),
            wait=True,
        )
    except UnexpectedResponse as exc:
        if exc.status_code == 404:
            return
        raise


async def delete_document(space_id: UUID, document_id: UUID) -> None:
    await _delete_document(collection_name(space_id), document_id)
    await _delete_document(image_collection_name(space_id), document_id)
