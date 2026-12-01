import logging
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.clients import s3
from app.core.exceptions import NotFound
from app.core.scope import Scope
from app.db.enums import ChunkType
from app.db.model.chunk import Chunk
from app.db.model.document import Document

logger = logging.getLogger(__name__)


async def image_url(session: AsyncSession, scope: Scope, *, chunk_id: UUID) -> str | None:
    row = (
        await session.execute(
            select(Chunk, Document)
            .join(Document, Document.id == Chunk.document_id)
            .where(
                Chunk.id == chunk_id,
                Chunk.env_id == scope.env_id,
                Document.deleted_at.is_(None),
            )
        )
    ).first()
    if row is None:
        raise NotFound(f"chunk '{chunk_id}' does not exist", code="chunk_not_found")

    chunk, document = row._tuple()
    if chunk.chunk_type is not ChunkType.image_caption:
        return None

    if chunk.figure_key:
        return s3.presigned_get_url(chunk.figure_key, filename=document.filename, inline=True)

    if document.mime_type.startswith("image/"):
        return s3.presigned_get_url(document.storage_key, filename=document.filename, inline=True)

    return None
