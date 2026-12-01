import logging
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.clients import qdrant
from app.core.config import settings
from app.db.enums import SpaceStatus
from app.db.model.collection import Collection
from app.db.model.embedding_space import EmbeddingSpace

logger = logging.getLogger(__name__)


async def _load_collection(session: AsyncSession, env_id: UUID, collection_id: UUID) -> Collection:
    collection = await session.scalar(
        select(Collection).where(
            Collection.id == collection_id,
            Collection.env_id == env_id,
            Collection.deleted_at.is_(None),
        )
    )
    if collection is None:
        raise LookupError(f"collection {collection_id} is gone")
    return collection


async def active_space(
    session: AsyncSession, *, env_id: UUID, collection_id: UUID
) -> EmbeddingSpace | None:
    collection = await _load_collection(session, env_id, collection_id)
    if collection.active_space_id is None:
        return None
    return await session.get(EmbeddingSpace, collection.active_space_id)


async def ensure_active_space(
    session: AsyncSession, *, org_id: UUID, env_id: UUID, collection_id: UUID
) -> EmbeddingSpace:
    collection = await _load_collection(session, env_id, collection_id)

    if collection.active_space_id is not None:
        current = await session.get(EmbeddingSpace, collection.active_space_id)
        if (
            current is not None
            and current.model_id == settings.model_embed
            and current.dims == settings.embed_dims
        ):
            await qdrant.ensure_collection(current.id, dims=current.dims)
            return current

        if current is not None:
            logger.warning(
                "embedding_space_superseded_reindex_required",
                extra={
                    "collection_id": str(collection_id),
                    "old_model": current.model_id,
                    "old_dims": current.dims,
                    "new_model": settings.model_embed,
                    "new_dims": settings.embed_dims,
                    "retired_space_id": str(current.id),
                },
            )
            current.status = SpaceStatus.retired

    space = EmbeddingSpace(
        org_id=org_id,
        env_id=env_id,
        collection_id=collection_id,
        model_id=settings.model_embed,
        dims=settings.embed_dims,
        status=SpaceStatus.active,
        activated_at=datetime.now(UTC),
    )
    session.add(space)
    await session.flush()

    collection.active_space_id = space.id
    await qdrant.ensure_collection(space.id, dims=space.dims)

    logger.info(
        "embedding_space_activated",
        extra={
            "collection_id": str(collection_id),
            "space_id": str(space.id),
            "model": space.model_id,
            "dims": space.dims,
        },
    )
    return space
