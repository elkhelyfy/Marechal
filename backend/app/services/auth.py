from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.exceptions import AuthenticationError, Conflict, NotFound
from app.core.security import (
    hash_password,
    hash_refresh_token,
    issue_access_token,
    mint_refresh_token,
    needs_rehash,
    verify_password,
)
from app.db.enums import MembershipRole
from app.db.model.org_membership import OrgMembership
from app.db.model.refresh_token import RefreshToken, RevokedReason
from app.db.model.user import User
from app.services.provisioning import touch_last_login


class TokenPair:
    __slots__ = ("access_expires_at", "access_token", "org_id", "refresh_token")

    def __init__(
        self, access_token: str, refresh_token: str, access_expires_at: datetime, org_id: UUID
    ):
        self.access_token = access_token
        self.refresh_token = refresh_token
        self.access_expires_at = access_expires_at
        self.org_id = org_id


async def log_in(
    session: AsyncSession, *, email: str, password: str, org_id: UUID | None = None
) -> tuple[User, TokenPair]:
    user = await session.scalar(select(User).where(User.email == email))

    if not verify_password(password, user.password_hash if user else None):
        raise AuthenticationError("invalid email or password")
    assert user is not None

    if needs_rehash(user.password_hash or ""):
        user.password_hash = hash_password(password)

    membership = await _resolve_membership(session, user_id=user.id, org_id=org_id)
    await touch_last_login(session, user)
    pair = await _issue_pair(session, user_id=user.id, org_id=membership.org_id)
    return user, pair


async def refresh(session: AsyncSession, *, presented_token: str) -> TokenPair:
    token_hash = hash_refresh_token(presented_token)
    row = await session.scalar(select(RefreshToken).where(RefreshToken.token_hash == token_hash))

    if row is None:
        raise AuthenticationError("invalid refresh token")

    now = datetime.now(UTC)

    if row.revoked_at is not None:
        if not row.was_rotated:
            raise AuthenticationError("refresh token is no longer valid")

        await _revoke_all_out_of_band(user_id=row.user_id, reason=RevokedReason.reuse_detected)
        raise AuthenticationError(
            "refresh token has already been used; all sessions revoked",
            code="token_reuse_detected",
        )

    if row.expires_at <= now:
        raise AuthenticationError("refresh token has expired", code="token_expired")

    membership = await session.scalar(
        select(OrgMembership).where(
            OrgMembership.user_id == row.user_id, OrgMembership.org_id == row.org_id
        )
    )
    if membership is None:
        await _revoke_all_out_of_band(user_id=row.user_id, reason=RevokedReason.membership_removed)
        raise AuthenticationError("session is no longer valid")

    row.revoked_at = now
    row.revoked_reason = RevokedReason.rotated
    return await _issue_pair(session, user_id=row.user_id, org_id=row.org_id)


async def log_out(
    session: AsyncSession, *, presented_token: str, all_sessions: bool = False
) -> None:
    token_hash = hash_refresh_token(presented_token)
    row = await session.scalar(select(RefreshToken).where(RefreshToken.token_hash == token_hash))
    if row is None:
        return

    now = datetime.now(UTC)
    if all_sessions:
        await _revoke_all_for_user(
            session, user_id=row.user_id, at=now, reason=RevokedReason.logout
        )
    elif row.revoked_at is None:
        row.revoked_at = now
        row.revoked_reason = RevokedReason.logout


async def change_password(
    session: AsyncSession,
    *,
    user_id: UUID,
    org_id: UUID,
    current_password: str,
    new_password: str,
) -> TokenPair:
    user = await session.get(User, user_id)
    if user is None:
        raise NotFound("user not found")

    if not verify_password(current_password, user.password_hash):
        raise AuthenticationError("current password is incorrect")

    if verify_password(new_password, user.password_hash):
        raise Conflict("new password must differ from the current one")

    user.password_hash = hash_password(new_password)
    user.must_change_password = False

    now = datetime.now(UTC)
    await _revoke_all_for_user(
        session, user_id=user_id, at=now, reason=RevokedReason.password_change
    )
    return await _issue_pair(session, user_id=user_id, org_id=org_id)


async def start_session(session: AsyncSession, *, user_id: UUID, org_id: UUID) -> TokenPair:
    return await _issue_pair(session, user_id=user_id, org_id=org_id)


async def switch_organization(
    session: AsyncSession, *, user_id: UUID, target_org_id: UUID
) -> TokenPair:
    membership = await _resolve_membership(session, user_id=user_id, org_id=target_org_id)
    return await _issue_pair(session, user_id=user_id, org_id=membership.org_id)


async def sweep_expired_tokens(session: AsyncSession) -> int:
    from sqlalchemy import delete

    result = await session.execute(
        delete(RefreshToken).where(RefreshToken.expires_at <= datetime.now(UTC))
    )
    return result.rowcount or 0


async def _resolve_membership(
    session: AsyncSession, *, user_id: UUID, org_id: UUID | None
) -> OrgMembership:
    if org_id is not None:
        membership = await session.scalar(
            select(OrgMembership).where(
                OrgMembership.user_id == user_id, OrgMembership.org_id == org_id
            )
        )
        if membership is None:
            raise AuthenticationError("not a member of that organization")
        return membership

    memberships = list(
        (
            await session.execute(
                select(OrgMembership)
                .where(OrgMembership.user_id == user_id)
                .order_by(OrgMembership.created_at)
            )
        ).scalars()
    )

    if not memberships:
        raise AuthenticationError("this account belongs to no organization")
    if len(memberships) > 1:
        raise Conflict(
            "this account belongs to several organizations; specify org_id",
            code="org_selection_required",
        )
    return memberships[0]


async def _issue_pair(session: AsyncSession, *, user_id: UUID, org_id: UUID) -> TokenPair:
    access_token, access_expires_at = issue_access_token(user_id, org_id)
    refresh_token, token_hash = mint_refresh_token()

    session.add(
        RefreshToken(
            user_id=user_id,
            org_id=org_id,
            token_hash=token_hash,
            expires_at=datetime.now(UTC) + timedelta(days=settings.refresh_token_ttl_days),
        )
    )
    await session.flush()

    return TokenPair(
        access_token=access_token,
        refresh_token=refresh_token,
        access_expires_at=access_expires_at,
        org_id=org_id,
    )


async def _revoke_all_out_of_band(*, user_id: UUID, reason: RevokedReason) -> None:
    from app.clients.pg import SessionLocal

    async with SessionLocal() as own_session:
        async with own_session.begin():
            await _revoke_all_for_user(
                own_session, user_id=user_id, at=datetime.now(UTC), reason=reason
            )


async def _revoke_all_for_user(
    session: AsyncSession, *, user_id: UUID, at: datetime, reason: RevokedReason
) -> None:
    await session.execute(
        update(RefreshToken)
        .where(RefreshToken.user_id == user_id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=at, revoked_reason=reason)
        .execution_options(synchronize_session=False)
    )


async def list_memberships(session: AsyncSession, *, user_id: UUID) -> list[OrgMembership]:
    return list(
        (
            await session.execute(
                select(OrgMembership)
                .where(OrgMembership.user_id == user_id)
                .order_by(OrgMembership.created_at)
            )
        ).scalars()
    )


def is_owner(role: MembershipRole) -> bool:
    return role == MembershipRole.owner
