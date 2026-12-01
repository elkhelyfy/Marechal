import logging
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

from redis.exceptions import RedisError
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql import Update

from app.clients import redis
from app.core.config import settings
from app.core.exceptions import Conflict, NotFound, ValidationFailed
from app.core.scope import Scope
from app.db.enums import EnvironmentKind
from app.db.model.chunk import Chunk, ChunkRelation
from app.db.model.collection import Collection
from app.db.model.document import Document
from app.db.model.embedding_space import EmbeddingSpace
from app.db.model.evaluation import EvalQuestion, EvalRun, EvalSuite
from app.db.session import set_promotion_target
from app.services import environments as environments_service
from app.services import reclaim

logger = logging.getLogger(__name__)

_UNIQUE_VIOLATION = "23505"


class CollectionView:
    __slots__ = (
        "created_at",
        "description",
        "document_count",
        "id",
        "name",
        "parser_id",
        "title",
    )

    def __init__(self, collection: Collection, document_count: int):
        self.id = collection.id
        self.name = collection.name
        self.title = collection.title
        self.description = collection.description
        self.parser_id = collection.parser_id
        self.created_at = collection.created_at
        self.document_count = document_count


async def list_collections(session: AsyncSession, scope: Scope) -> list[CollectionView]:
    rows = (
        await session.execute(
            select(Collection, func.count(Document.id))
            .outerjoin(
                Document,
                (Document.collection_id == Collection.id) & (Document.deleted_at.is_(None)),
            )
            .where(Collection.env_id == scope.env_id, Collection.deleted_at.is_(None))
            .group_by(Collection.id)
            .order_by(Collection.created_at.desc())
        )
    ).all()
    return [CollectionView(c, count) for c, count in (row._tuple() for row in rows)]


async def get_collection(session: AsyncSession, scope: Scope, *, name: str) -> CollectionView:
    collection = await _load(session, scope, name=name)
    count = await session.scalar(
        select(func.count(Document.id)).where(
            Document.collection_id == collection.id, Document.deleted_at.is_(None)
        )
    )
    return CollectionView(collection, count or 0)


async def create_collection(
    session: AsyncSession,
    scope: Scope,
    *,
    name: str,
    title: str | None = None,
    description: str | None = None,
) -> CollectionView:
    collection = Collection(
        org_id=scope.org_id,
        env_id=scope.env_id,
        name=name,
        title=title,
        description=description,
    )
    session.add(collection)
    try:
        await session.flush()
    except IntegrityError as exc:
        raise Conflict(
            f"a collection named '{name}' already exists in {scope.kind.value}",
            code="collection_exists",
        ) from exc

    return CollectionView(collection, 0)


async def ensure_collection(
    session: AsyncSession,
    scope: Scope,
    *,
    name: str,
    title: str | None = None,
    description: str | None = None,
) -> tuple[CollectionView, bool]:
    try:
        async with session.begin_nested():
            collection = Collection(
                org_id=scope.org_id,
                env_id=scope.env_id,
                name=name,
                title=title,
                description=description,
            )
            session.add(collection)
            await session.flush()
    except IntegrityError as exc:
        if getattr(exc.orig, "sqlstate", None) != _UNIQUE_VIOLATION:
            raise
        return await get_collection(session, scope, name=name), False

    return CollectionView(collection, 0), True


async def update_collection(
    session: AsyncSession,
    scope: Scope,
    *,
    name: str,
    title: str | None = None,
    description: str | None = None,
    title_set: bool = False,
    description_set: bool = False,
) -> CollectionView:
    collection = await _load(session, scope, name=name)

    if title_set:
        collection.title = title
    if description_set:
        collection.description = description

    count = await session.scalar(
        select(func.count(Document.id)).where(
            Document.collection_id == collection.id, Document.deleted_at.is_(None)
        )
    )
    return CollectionView(collection, count or 0)


async def delete_collection(session: AsyncSession, scope: Scope, *, name: str) -> None:
    collection = await _load(session, scope, name=name)
    collection.deleted_at = datetime.now(UTC)

    try:
        pool = await redis.arq_pool()
        await pool.enqueue_job(
            reclaim.RECLAIM_TASK,
            str(collection.id),
            str(scope.env_id),
            _defer_by=timedelta(hours=settings.reclaim_grace_hours),
        )
    except (RedisError, OSError) as exc:
        logger.error(
            "reclaim_enqueue_failed",
            extra={"collection_id": str(collection.id), "error": str(exc)},
        )


async def promote_collection(
    session: AsyncSession, scope: Scope, *, name: str, target: EnvironmentKind
) -> CollectionView:
    if target is scope.kind:
        raise ValidationFailed(
            f"'{name}' is already in {scope.kind.value}", code="same_environment"
        )

    target_env_id = await environments_service.resolve_env_id(
        session, org_id=scope.org_id, kind=target
    )

    collection = await _load(session, scope, name=name)

    await set_promotion_target(session, target_env_id)

    for statement in _restamp_statements(
        collection_id=collection.id, source=scope.env_id, target=target_env_id
    ):
        await session.execute(statement)

    collection.env_id = target_env_id
    collection.parser_id = None
    try:
        await session.flush()
    except IntegrityError as exc:
        raise Conflict(
            f"a collection named '{name}' already exists in {target.value}",
            code="collection_exists",
        ) from exc

    await set_promotion_target(session, None)

    count = await session.scalar(
        select(func.count(Document.id)).where(
            Document.collection_id == collection.id, Document.deleted_at.is_(None)
        )
    )
    return CollectionView(collection, count or 0)


def _restamp_statements(*, collection_id: UUID, source: UUID, target: UUID) -> list[Update]:
    chunks_of_collection = select(Chunk.id).where(Chunk.collection_id == collection_id)
    suites_of_collection = select(EvalSuite.id).where(EvalSuite.collection_id == collection_id)

    def move(model: type, *predicates: Any) -> Update:
        return update(model).where(model.env_id == source, *predicates).values(env_id=target)

    return [
        move(Document, Document.collection_id == collection_id),
        move(Chunk, Chunk.collection_id == collection_id),
        move(ChunkRelation, ChunkRelation.from_chunk_id.in_(chunks_of_collection)),
        move(EmbeddingSpace, EmbeddingSpace.collection_id == collection_id),
        move(EvalSuite, EvalSuite.collection_id == collection_id),
        move(EvalQuestion, EvalQuestion.suite_id.in_(suites_of_collection)),
        move(EvalRun, EvalRun.suite_id.in_(suites_of_collection)),
    ]


async def resolve_collection_id(session: AsyncSession, scope: Scope, *, name: str) -> UUID:
    return (await _load(session, scope, name=name)).id


async def _load(session: AsyncSession, scope: Scope, *, name: str) -> Collection:
    collection = await session.scalar(
        select(Collection).where(
            Collection.env_id == scope.env_id,
            Collection.name == name,
            Collection.deleted_at.is_(None),
        )
    )
    if collection is None:
        raise NotFound(f"no collection named '{name}' in {scope.kind.value}")
    return collection
