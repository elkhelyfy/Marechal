from uuid import UUID

from fastapi import APIRouter, Query, status

from app.api.deps import PrincipalDep, Requires, SessionDep
from app.core.permissions import Permission
from app.db.enums import EnvironmentKind
from app.schemas.api_key import (
    ApiKeyListResponse,
    ApiKeyResponse,
    CreateApiKeyRequest,
    RenameApiKeyRequest,
    RotatedKeyResponse,
)
from app.schemas.auth import MintedKeyResponse
from app.services import api_keys as api_keys_service

router = APIRouter(prefix="/keys", tags=["api-keys"])


def _key_response(view: api_keys_service.ApiKeyView) -> ApiKeyResponse:
    return ApiKeyResponse(
        id=view.id,
        name=view.name,
        env_id=view.env_id,
        env=view.env_kind,
        key_prefix=view.key_prefix,
        scopes=view.permissions,
        request_count=view.request_count,
        last_used_at=view.last_used_at,
        revoked_at=view.revoked_at,
        created_at=view.created_at,
        is_active=view.is_active,
    )


@router.get(
    "",
    response_model=ApiKeyListResponse,
    dependencies=[Requires(Permission.key_read)],
)
async def list_keys(
    session: SessionDep,
    principal: PrincipalDep,
    env: EnvironmentKind | None = Query(default=None, description="Narrow to one environment."),
    include_revoked: bool = Query(default=False, description="Include revoked keys."),
) -> ApiKeyListResponse:
    keys = await api_keys_service.list_keys(
        session, org_id=principal.org_id, kind=env, include_revoked=include_revoked
    )
    return ApiKeyListResponse(keys=[_key_response(k) for k in keys])


@router.post(
    "",
    response_model=MintedKeyResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Requires(Permission.key_create)],
)
async def create_key(
    payload: CreateApiKeyRequest, session: SessionDep, principal: PrincipalDep
) -> MintedKeyResponse:
    minted = await api_keys_service.mint_key(
        session,
        org_id=principal.org_id,
        kind=payload.env,
        name=payload.name,
        scopes=payload.scopes,
    )
    return MintedKeyResponse(
        key_id=minted.key_id,
        environment=minted.env_kind,
        key_prefix=minted.key_prefix,
        api_key=minted.full_key,
    )


@router.patch(
    "/{key_id}",
    response_model=ApiKeyResponse,
    dependencies=[Requires(Permission.key_update)],
)
async def rename_key(
    key_id: UUID,
    payload: RenameApiKeyRequest,
    session: SessionDep,
    principal: PrincipalDep,
) -> ApiKeyResponse:
    view = await api_keys_service.rename_key(
        session, org_id=principal.org_id, key_id=key_id, name=payload.name
    )
    return _key_response(view)


@router.post(
    "/{key_id}/rotate",
    response_model=RotatedKeyResponse,
    dependencies=[Requires(Permission.key_create, Permission.key_revoke)],
)
async def rotate_key(
    key_id: UUID, session: SessionDep, principal: PrincipalDep
) -> RotatedKeyResponse:
    minted, revoked = await api_keys_service.rotate_key(
        session, org_id=principal.org_id, key_id=key_id
    )
    return RotatedKeyResponse(
        key_id=minted.key_id,
        env=minted.env_kind,
        key_prefix=minted.key_prefix,
        api_key=minted.full_key,
        revoked_key_id=revoked.id,
    )


@router.delete(
    "/{key_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Requires(Permission.key_revoke)],
)
async def revoke_key(key_id: UUID, session: SessionDep, principal: PrincipalDep) -> None:
    await api_keys_service.revoke_key(session, org_id=principal.org_id, key_id=key_id)
