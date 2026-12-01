from typing import Annotated

from fastapi import APIRouter, Path, Response, status

from app.api.deps import RequiresKeyScope, SessionDep, TenantDep
from app.api.mapping import collection_response
from app.core.permissions import KeyScope
from app.schemas.collection import (
    COLLECTION_NAME_PATTERN,
    CollectionListResponse,
    CollectionResponse,
    EnsureCollectionRequest,
    UpdateCollectionRequest,
)
from app.services import collections as collections_service

router = APIRouter(prefix="/collections", tags=["collections"])


@router.put(
    "/{name}",
    response_model=CollectionResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[RequiresKeyScope(KeyScope.manage)],
)
async def ensure_collection(
    name: Annotated[
        str,
        Path(
            pattern=COLLECTION_NAME_PATTERN,
            description="Lowercase slug. Immutable once created — this is the permanent id.",
        ),
    ],
    payload: EnsureCollectionRequest,
    session: SessionDep,
    ctx: TenantDep,
    response: Response,
) -> CollectionResponse:
    view, created = await collections_service.ensure_collection(
        session,
        ctx,
        name=name,
        title=payload.title,
        description=payload.description,
    )
    if not created:
        response.status_code = status.HTTP_200_OK
    return collection_response(view)


@router.get(
    "",
    response_model=CollectionListResponse,
    dependencies=[RequiresKeyScope(KeyScope.query)],
)
async def list_collections(session: SessionDep, ctx: TenantDep) -> CollectionListResponse:
    views = await collections_service.list_collections(session, ctx)
    return CollectionListResponse(collections=[collection_response(v) for v in views])


@router.get(
    "/{name}",
    response_model=CollectionResponse,
    dependencies=[RequiresKeyScope(KeyScope.query)],
)
async def get_collection(name: str, session: SessionDep, ctx: TenantDep) -> CollectionResponse:
    return collection_response(await collections_service.get_collection(session, ctx, name=name))


@router.patch(
    "/{name}",
    response_model=CollectionResponse,
    dependencies=[RequiresKeyScope(KeyScope.manage)],
)
async def update_collection(
    name: str,
    payload: UpdateCollectionRequest,
    session: SessionDep,
    ctx: TenantDep,
) -> CollectionResponse:
    view = await collections_service.update_collection(
        session,
        ctx,
        name=name,
        title=payload.title,
        description=payload.description,
        title_set="title" in payload.model_fields_set,
        description_set="description" in payload.model_fields_set,
    )
    return collection_response(view)


@router.delete(
    "/{name}",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[RequiresKeyScope(KeyScope.manage)],
)
async def delete_collection(name: str, session: SessionDep, ctx: TenantDep) -> None:
    await collections_service.delete_collection(session, ctx, name=name)
