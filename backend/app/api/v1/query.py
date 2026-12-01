from fastapi import APIRouter
from sse_starlette.sse import EventSourceResponse

from app.api.deps import IdempotencyDep, RequiresKeyScope, SessionDep, TenantDep
from app.api.mapping import query_response
from app.core.permissions import KeyScope
from app.schemas.query import QueryRequest, QueryResponse
from app.services import idempotency as idempotency_service
from app.services import query as query_service
from app.services import query_stream as query_stream_service

router = APIRouter(prefix="/collections/{collection_name}", tags=["query"])


@router.post(
    "/query",
    response_model=QueryResponse,
    dependencies=[RequiresKeyScope(KeyScope.query)],
)
async def run_query(
    collection_name: str,
    body: QueryRequest,
    session: SessionDep,
    ctx: TenantDep,
    idem: IdempotencyDep,
) -> QueryResponse:
    replay = await idempotency_service.check(session, ctx.api_key_id, idem)
    if replay is not None:
        return QueryResponse.model_validate(replay)

    result = await query_service.query(
        session,
        ctx,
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
        api_key_id=ctx.api_key_id,
    )
    response = query_response(result)
    await idempotency_service.record(
        session, ctx.api_key_id, idem, response.model_dump(mode="json")
    )
    return response


@router.post(
    "/query/stream",
    dependencies=[RequiresKeyScope(KeyScope.query)],
    response_class=EventSourceResponse,
)
async def run_query_stream(
    collection_name: str,
    body: QueryRequest,
    session: SessionDep,
    ctx: TenantDep,
) -> EventSourceResponse:
    return EventSourceResponse(
        query_stream_service.query_stream(
            session,
            ctx,
            collection_name=collection_name,
            question=body.question,
            top_k=body.top_k,
            document_id=body.document_id,
            dense_weight=body.dense_weight,
            lexical_weight=body.lexical_weight,
            image_weight=body.image_weight,
            strict=body.strict,
            api_key_id=ctx.api_key_id,
        ),
        ping=None,
        headers={
            "X-Accel-Buffering": "no",
            "Cache-Control": "no-cache",
        },
    )
