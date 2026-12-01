import logging
from uuid import UUID

from sqlalchemy import delete, exists, select

from app.clients import meili, qdrant, s3
from app.core.config import settings
from app.db.model.chunk import Chunk
from app.db.model.collection import Collection
from app.db.model.document import Document
from app.db.model.embedding_space import EmbeddingSpace
from app.db.session import tenant_session
from app.pipeline import figures

logger = logging.getLogger(__name__)

RECLAIM_TASK = "reclaim_collection_task"

_DELETE_BATCH = 10_000


async def reclaim_collection(collection_id: UUID, env_id: UUID) -> dict[str, int | str]:
    async with tenant_session(env_id) as session:
        collection = await session.scalar(
            select(Collection).where(Collection.id == collection_id, Collection.env_id == env_id)
        )
        if collection is None:
            logger.info("reclaim_skipped_gone", extra={"collection_id": str(collection_id)})
            return {"status": "already_gone"}

        if collection.deleted_at is None:
            logger.info("reclaim_skipped_restored", extra={"collection_id": str(collection_id)})
            return {"status": "restored"}

        space_ids = list(
            (
                await session.scalars(
                    select(EmbeddingSpace.id).where(
                        EmbeddingSpace.collection_id == collection_id,
                        EmbeddingSpace.env_id == env_id,
                    )
                )
            ).all()
        )
        org_id = collection.org_id
        storage_keys = set(
            (
                await session.scalars(
                    select(Document.storage_key).where(
                        Document.collection_id == collection_id,
                        Document.env_id == env_id,
                    )
                )
            ).all()
        )
        figure_keys = {
            key
            for key in (
                await session.scalars(
                    select(Chunk.figure_key).where(
                        Chunk.collection_id == collection_id,
                        Chunk.env_id == env_id,
                        Chunk.figure_key.is_not(None),
                    )
                )
            ).all()
            if key
        }

    if settings.meili_enabled:
        await meili.drop_index(collection_id)

    for space_id in space_ids:
        await qdrant.drop_collection(space_id)

    reclaimed_objects = await _delete_unreferenced_objects(
        env_id, org_id=org_id, collection_id=collection_id, storage_keys=storage_keys
    )
    reclaimed_figures = await figures.discard(figure_keys)

    chunks_deleted = 0
    async with tenant_session(env_id) as session:
        while True:
            batch = list(
                (
                    await session.scalars(
                        select(Chunk.id)
                        .where(Chunk.collection_id == collection_id, Chunk.env_id == env_id)
                        .limit(_DELETE_BATCH)
                    )
                ).all()
            )
            if not batch:
                break
            await session.execute(delete(Chunk).where(Chunk.id.in_(batch)))
            chunks_deleted += len(batch)
            if len(batch) < _DELETE_BATCH:
                break

        documents_deleted = (
            await session.execute(
                delete(Document).where(
                    Document.collection_id == collection_id, Document.env_id == env_id
                )
            )
        ).rowcount
        await session.execute(
            delete(EmbeddingSpace).where(
                EmbeddingSpace.collection_id == collection_id,
                EmbeddingSpace.env_id == env_id,
            )
        )
        await session.execute(
            delete(Collection).where(Collection.id == collection_id, Collection.env_id == env_id)
        )

    summary: dict[str, int | str] = {
        "status": "reclaimed",
        "chunks": chunks_deleted,
        "documents": documents_deleted or 0,
        "spaces": len(space_ids),
        "objects": reclaimed_objects,
        "figures": reclaimed_figures,
    }
    logger.info("reclaim_done", extra={"collection_id": str(collection_id), **summary})
    return summary


async def _delete_unreferenced_objects(
    env_id: UUID, *, org_id: UUID, collection_id: UUID, storage_keys: set[str]
) -> int:
    if not storage_keys:
        return 0

    deleted = 0
    async with tenant_session(env_id) as session:
        for key in storage_keys:
            still_referenced = await session.scalar(
                select(
                    exists().where(
                        Document.org_id == org_id,
                        Document.storage_key == key,
                        Document.collection_id != collection_id,
                        Document.deleted_at.is_(None),
                    )
                )
            )
            if still_referenced:
                logger.debug("reclaim_object_shared", extra={"storage_key": key})
                continue
            await s3.delete(key)
            deleted += 1

    return deleted
