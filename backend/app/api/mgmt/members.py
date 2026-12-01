from uuid import UUID

from fastapi import APIRouter, status

from app.api.deps import PrincipalDep, Requires, SessionDep
from app.core.permissions import Permission
from app.schemas.auth import UserResponse
from app.schemas.member import (
    MemberListResponse,
    MemberResponse,
    ProvisionUserRequest,
    ProvisionUserResponse,
    UpdateRoleRequest,
)
from app.services import members as members_service
from app.services import provisioning

router = APIRouter(prefix="/members", tags=["members"])


@router.get(
    "",
    response_model=MemberListResponse,
    dependencies=[Requires(Permission.member_read)],
)
async def list_members(session: SessionDep, principal: PrincipalDep) -> MemberListResponse:
    members = await members_service.list_members(session, org_id=principal.org_id)
    return MemberListResponse(
        members=[
            MemberResponse(
                user_id=m.user_id,
                email=m.email,
                name=m.name,
                role=m.role,
                joined_at=m.joined_at,
                must_change_password=m.must_change_password,
            )
            for m in members
        ]
    )


@router.post(
    "",
    response_model=ProvisionUserResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Requires(Permission.member_invite)],
)
async def provision_user(
    payload: ProvisionUserRequest, session: SessionDep, principal: PrincipalDep
) -> ProvisionUserResponse:
    user, default_password = await provisioning.provision_user(
        session,
        actor_role=principal.role,
        org_id=principal.org_id,
        email=payload.email,
        role=payload.role,
        name=payload.name,
    )
    return ProvisionUserResponse(
        user=UserResponse(
            id=user.id,
            email=user.email,
            name=user.name,
            must_change_password=user.must_change_password,
            created_at=user.created_at,
            last_login_at=user.last_login_at,
        ),
        role=payload.role,
        default_password=default_password,
    )


@router.patch(
    "/{user_id}/role",
    response_model=MemberResponse,
    dependencies=[Requires(Permission.member_update_role)],
)
async def update_role(
    user_id: UUID,
    payload: UpdateRoleRequest,
    session: SessionDep,
    principal: PrincipalDep,
) -> MemberResponse:
    await members_service.update_role(
        session,
        actor_user_id=principal.user_id,
        actor_role=principal.role,
        org_id=principal.org_id,
        target_user_id=user_id,
        new_role=payload.role,
    )

    updated = next(
        m
        for m in await members_service.list_members(session, org_id=principal.org_id)
        if m.user_id == user_id
    )
    return MemberResponse(
        user_id=updated.user_id,
        email=updated.email,
        name=updated.name,
        role=updated.role,
        joined_at=updated.joined_at,
        must_change_password=updated.must_change_password,
    )


@router.delete(
    "/{user_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Requires(Permission.member_remove)],
)
async def remove_member(user_id: UUID, session: SessionDep, principal: PrincipalDep) -> None:
    await members_service.remove_member(
        session,
        actor_user_id=principal.user_id,
        actor_role=principal.role,
        org_id=principal.org_id,
        target_user_id=user_id,
    )
