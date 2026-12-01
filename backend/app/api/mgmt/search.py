from fastapi import APIRouter

from app.api.deps import EnvScopeDep, Requires, SessionDep
from app.core.permissions import Permission
from app.schemas.search import SearchRequest, SearchResponse
from app.services import search as search_service

router = APIRouter(prefix="/collections/{collection_name}", tags=["search"])


@router.post(
    "/search",
    response_model=SearchResponse,
    dependencies=[Requires(Permission.query_execute)],
)
async def search_collection(
    collection_name: str,
    body: SearchRequest,
    session: SessionDep,
    scope: EnvScopeDep,
) -> SearchResponse:
    return await search_service.search(
        session,
        scope,
        collection_name=collection_name,
        query=body.query,
        mode=body.mode,
        top_k=body.top_k,
        document_id=body.document_id,
        chunk_type=body.chunk_type,
        mime_type=body.mime_type,
    )
