from uuid import UUID

from fastapi import APIRouter
from pydantic import BaseModel

from app.api.deps import EnvScopeDep, Requires, SessionDep
from app.core.permissions import Permission
from app.services import chunks as chunks_service

router = APIRouter(prefix="/chunks", tags=["chunks"])


class ChunkImageResponse(BaseModel):
    chunk_id: UUID
    image_url: str | None


@router.get(
    "/{chunk_id}/image",
    response_model=ChunkImageResponse,
    dependencies=[Requires(Permission.query_execute)],
)
async def get_chunk_image(
    chunk_id: UUID, session: SessionDep, scope: EnvScopeDep
) -> ChunkImageResponse:
    return ChunkImageResponse(
        chunk_id=chunk_id,
        image_url=await chunks_service.image_url(session, scope, chunk_id=chunk_id),
    )
