import argparse
import asyncio
import sys
from collections import defaultdict
from pathlib import Path
from uuid import UUID

from sqlalchemy import select

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.ai import image_embed, provider
from app.clients import qdrant
from app.clients import redis as redis_client
from app.core.config import settings
from app.core.logging import configure as configure_logging
from app.db.enums import EnvironmentKind
from app.db.model.chunk import Chunk
from app.db.model.collection import Collection
from app.db.model.document import Document
from app.db.model.environment import Environment
from app.db.session import management_session, tenant_session
from app.pipeline import figure_vectors
from app.pipeline.figure_vectors import Figure


async def _environments(kind: EnvironmentKind) -> list[tuple[UUID, UUID]]:
    async with management_session() as session:
        rows = (
            await session.execute(
                select(Environment.id, Environment.org_id)
                .where(Environment.kind == kind)
                .order_by(Environment.created_at)
            )
        ).all()
    return [(row.id, row.org_id) for row in rows]


async def _plan(env_id: UUID) -> dict[tuple[UUID, UUID, UUID], list[Figure]]:
    groups: dict[tuple[UUID, UUID, UUID], list[Figure]] = defaultdict(list)

    async with tenant_session(env_id) as session:
        rows = (
            await session.execute(
                select(
                    Chunk.id,
                    Chunk.figure_key,
                    Chunk.chunk_index,
                    Chunk.page_number,
                    Chunk.collection_id,
                    Chunk.document_id,
                    Collection.active_space_id,
                )
                .join(Collection, Collection.id == Chunk.collection_id)
                .join(Document, Document.id == Chunk.document_id)
                .where(
                    Chunk.env_id == env_id,
                    Chunk.figure_key.is_not(None),
                    Document.deleted_at.is_(None),
                    Collection.active_space_id.is_not(None),
                )
                .order_by(Chunk.document_id, Chunk.chunk_index)
            )
        ).all()

    for row in rows:
        key = (row.collection_id, row.active_space_id, row.document_id)
        groups[key].append(
            Figure(
                chunk_id=row.id,
                figure_key=row.figure_key,
                chunk_index=row.chunk_index,
                page_number=row.page_number,
            )
        )
    return groups


async def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--env",
        required=True,
        choices=[k.value for k in EnvironmentKind],
        help="which environment of every organization to backfill",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="count what would be embedded and spend nothing",
    )
    args = parser.parse_args()

    configure_logging()

    if not settings.image_search_enabled:
        print(
            "IMAGE_SEARCH_ENABLED is false. Turn it on (and set COHERE_API_KEY) before "
            "backfilling — with the arm off nothing would read these vectors."
        )
        return 1

    environments = await _environments(EnvironmentKind(args.env))
    if not environments:
        print(f"no {args.env} environment exists yet")
        return 0

    plans = [(env_id, org_id, await _plan(env_id)) for env_id, org_id in environments]
    figures = sum(len(items) for _, _, groups in plans for items in groups.values())
    documents = sum(len(groups) for _, _, groups in plans)
    print(
        f"{args.env}: {figures} stored crops across {documents} documents "
        f"in {len(environments)} environments"
    )
    if args.dry_run or not figures:
        return 0

    await image_embed.verify_model()

    stored = 0
    for env_id, org_id, groups in plans:
        for (collection_id, space_id, document_id), items in groups.items():
            landed = await figure_vectors.store(
                items,
                space_id=space_id,
                org_id=org_id,
                env_id=env_id,
                collection_id=collection_id,
                document_id=document_id,
            )
            stored += landed
            print(f"  {document_id}  {landed}/{len(items)}")

    print(f"done: {stored}/{figures} figures now carry an image vector")
    if stored < figures:
        print(
            "the shortfall is figures whose crop is missing, oversized or rejected — "
            "each one stays retrievable by its description; see the log for "
            "image_embed_* warnings"
        )
    return 0


if __name__ == "__main__":
    try:
        code = asyncio.run(main())
    finally:
        asyncio.run(provider.close_all())
        asyncio.run(qdrant.close())
        asyncio.run(redis_client.close())
    raise SystemExit(code)
