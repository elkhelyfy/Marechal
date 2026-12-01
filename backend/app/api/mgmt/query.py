from typing import Annotated

from fastapi import APIRouter, Query
from sse_starlette.sse import EventSourceResponse

from app.api.deps import EnvScopeDep, Requires, SessionDep
from app.api.mapping import query_response as _response
from app.core.exceptions import ValidationFailed
from app.core.permissions import Permission
from app.schemas.query import QueryRequest, QueryResponse
from app.services import collections as collections_service
from app.services import query as query_service
from app.services import query_stream as query_stream_service

router = APIRouter(prefix="/collections/{collection_name}", tags=["query"])


@router.post(
    "/query",
    response_model=QueryResponse,
    dependencies=[Requires(Permission.query_execute)],
)
async def run_query(
    collection_name: str,
    body: QueryRequest,
    session: SessionDep,
    scope: EnvScopeDep,
) -> QueryResponse:
    result = await query_service.query(
        session,
        scope,
        collection_name=collection_name,
        question=body.question,
        top_k=body.top_k,
        do_generate=body.generate,
        document_id=body.document_id,
        use_cache=body.use_cache,
        dense_weight=body.dense_weight,
        lexical_weight=body.lexical_weight,
        image_weight=body.image_weight,
        strict=body.strict,
    )
    return _response(result)


@router.post(
    "/query/stream",
    dependencies=[Requires(Permission.query_execute)],
    response_class=EventSourceResponse,
)
async def run_query_stream(
    collection_name: str,
    body: QueryRequest,
    session: SessionDep,
    scope: EnvScopeDep,
) -> EventSourceResponse:
    return EventSourceResponse(
        query_stream_service.query_stream(
            session,
            scope,
            collection_name=collection_name,
            question=body.question,
            top_k=body.top_k,
            document_id=body.document_id,
            dense_weight=body.dense_weight,
            lexical_weight=body.lexical_weight,
            image_weight=body.image_weight,
            strict=body.strict,
        ),
        ping=None,
        headers={
            "X-Accel-Buffering": "no",
            "Cache-Control": "no-cache",
        },
    )


@router.delete(
    "/query/cache",
    status_code=204,
    dependencies=[Requires(Permission.collection_update)],
)
async def clear_query_cache(
    collection_name: str,
    session: SessionDep,
    scope: EnvScopeDep,
) -> None:
    collection_id = await collections_service.resolve_collection_id(
        session, scope, name=collection_name
    )
    await query_service.invalidate_cache(collection_id)


@router.get(
    "/retrieval-debug",
    response_model=QueryResponse,
    dependencies=[Requires(Permission.query_execute)],
)
async def retrieval_debug(
    collection_name: str,
    session: SessionDep,
    scope: EnvScopeDep,
    q: Annotated[str, Query(min_length=1, max_length=4000, description="The question.")],
    top_k: Annotated[int, Query(ge=1, le=50)] = 10,
    dense_weight: Annotated[float | None, Query(ge=0.0, le=10.0)] = None,
    lexical_weight: Annotated[float | None, Query(ge=0.0, le=10.0)] = None,
    image_weight: Annotated[float | None, Query(ge=0.0, le=10.0)] = None,
) -> QueryResponse:
    if dense_weight == 0.0 and lexical_weight == 0.0:
        raise ValidationFailed(
            "dense_weight and lexical_weight cannot both be 0 — at least one half of "
            "the hybrid search has to count for something"
        )

    result = await query_service.query(
        session,
        scope,
        collection_name=collection_name,
        question=q,
        top_k=top_k,
        do_generate=False,
        use_cache=False,
        dense_weight=dense_weight,
        lexical_weight=lexical_weight,
        image_weight=image_weight,
    )
    return _response(result)
