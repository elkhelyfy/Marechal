from fastapi import APIRouter, status

from app.api.deps import PrincipalDep, ProvisionalPrincipalDep, SessionDep
from app.schemas.auth import (
    ChangePasswordRequest,
    LoginRequest,
    LogoutRequest,
    MembershipResponse,
    MeResponse,
    RefreshRequest,
    SignupRequest,
    SignupResponse,
    SwitchOrgRequest,
    TokenResponse,
    UserResponse,
)
from app.services import auth as auth_service
from app.services import provisioning

router = APIRouter(prefix="/auth", tags=["auth"])


def _user_response(user) -> UserResponse:
    return UserResponse(
        id=user.id,
        email=user.email,
        name=user.name,
        must_change_password=user.must_change_password,
        created_at=user.created_at,
        last_login_at=user.last_login_at,
    )


def _token_response(pair: auth_service.TokenPair) -> TokenResponse:
    return TokenResponse(
        access_token=pair.access_token,
        refresh_token=pair.refresh_token,
        expires_at=pair.access_expires_at,
        org_id=pair.org_id,
    )


@router.post("/signup", response_model=SignupResponse, status_code=status.HTTP_201_CREATED)
async def signup(payload: SignupRequest, session: SessionDep) -> SignupResponse:
    user, org = await provisioning.sign_up(
        session,
        email=payload.email,
        password=payload.password,
        org_name=payload.org_name,
        name=payload.name,
    )
    pair = await auth_service.start_session(session, user_id=user.id, org_id=org.id)

    return SignupResponse(
        user=_user_response(user),
        org_id=org.id,
        org_name=org.name,
        tokens=_token_response(pair),
    )


@router.post("/login", response_model=TokenResponse)
async def login(payload: LoginRequest, session: SessionDep) -> TokenResponse:
    _, pair = await auth_service.log_in(
        session, email=payload.email, password=payload.password, org_id=payload.org_id
    )
    return _token_response(pair)


@router.post("/refresh", response_model=TokenResponse)
async def refresh(payload: RefreshRequest, session: SessionDep) -> TokenResponse:
    pair = await auth_service.refresh(session, presented_token=payload.refresh_token)
    return _token_response(pair)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(
    payload: LogoutRequest, session: SessionDep, principal: ProvisionalPrincipalDep
) -> None:
    await auth_service.log_out(
        session,
        presented_token=payload.refresh_token,
        all_sessions=payload.all_sessions,
    )


@router.post("/change-password", response_model=TokenResponse)
async def change_password(
    payload: ChangePasswordRequest,
    session: SessionDep,
    principal: ProvisionalPrincipalDep,
) -> TokenResponse:
    pair = await auth_service.change_password(
        session,
        user_id=principal.user_id,
        org_id=principal.org_id,
        current_password=payload.current_password,
        new_password=payload.new_password,
    )
    return _token_response(pair)


@router.post("/switch-org", response_model=TokenResponse)
async def switch_org(
    payload: SwitchOrgRequest, session: SessionDep, principal: PrincipalDep
) -> TokenResponse:
    pair = await auth_service.switch_organization(
        session, user_id=principal.user_id, target_org_id=payload.org_id
    )
    return _token_response(pair)


@router.get("/me", response_model=MeResponse)
async def me(session: SessionDep, principal: ProvisionalPrincipalDep) -> MeResponse:
    from app.db.model.organization import Organization
    from app.db.model.user import User

    user = await session.get(User, principal.user_id)
    assert user is not None

    org = await session.get(Organization, principal.org_id)
    assert org is not None

    memberships = await auth_service.list_memberships(session, user_id=principal.user_id)

    return MeResponse(
        user=_user_response(user),
        org_id=principal.org_id,
        org_name=org.name,
        role=principal.role,
        permissions=sorted(p.value for p in principal.permissions),
        organizations=[
            MembershipResponse(org_id=m.org_id, role=m.role, joined_at=m.created_at)
            for m in memberships
        ],
    )
