from fastapi import APIRouter, status

from app.api.deps import EnvScopeDep, Requires, SessionDep
from app.api.mapping import collection_response as _response
from app.core.permissions import Permission
from app.schemas.collection import (
    CollectionListResponse,
    CollectionResponse,
    CreateCollectionRequest,
    PromoteCollectionRequest,
    UpdateCollectionRequest,
)
from app.services import collections as collections_service

router = APIRouter(prefix="/collections", tags=["collections"])


@router.get(
    "",
    response_model=CollectionListResponse,
    dependencies=[Requires(Permission.collection_read)],
)
async def list_collections(session: SessionDep, scope: EnvScopeDep) -> CollectionListResponse:
    views = await collections_service.list_collections(session, scope)
    return CollectionListResponse(collections=[_response(v) for v in views])


@router.post(
    "",
    response_model=CollectionResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Requires(Permission.collection_create)],
)
async def create_collection(
    payload: CreateCollectionRequest, session: SessionDep, scope: EnvScopeDep
) -> CollectionResponse:
    view = await collections_service.create_collection(
        session,
        scope,
        name=payload.name,
        title=payload.title,
        description=payload.description,
    )
    return _response(view)


@router.get(
    "/{name}",
    response_model=CollectionResponse,
    dependencies=[Requires(Permission.collection_read)],
)
async def get_collection(name: str, session: SessionDep, scope: EnvScopeDep) -> CollectionResponse:
    return _response(await collections_service.get_collection(session, scope, name=name))


@router.patch(
    "/{name}",
    response_model=CollectionResponse,
    dependencies=[Requires(Permission.collection_update)],
)
async def update_collection(
    name: str,
    payload: UpdateCollectionRequest,
    session: SessionDep,
    scope: EnvScopeDep,
) -> CollectionResponse:
    view = await collections_service.update_collection(
        session,
        scope,
        name=name,
        title=payload.title,
        description=payload.description,
        title_set="title" in payload.model_fields_set,
        description_set="description" in payload.model_fields_set,
    )
    return _response(view)


@router.delete(
    "/{name}",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Requires(Permission.collection_delete)],
)
async def delete_collection(name: str, session: SessionDep, scope: EnvScopeDep) -> None:
    await collections_service.delete_collection(session, scope, name=name)


@router.post(
    "/{name}/promote",
    response_model=CollectionResponse,
    dependencies=[Requires(Permission.env_promote)],
)
async def promote_collection(
    name: str,
    payload: PromoteCollectionRequest,
    session: SessionDep,
    scope: EnvScopeDep,
) -> CollectionResponse:
    view = await collections_service.promote_collection(
        session, scope, name=name, target=payload.target
    )
    return _response(view)
