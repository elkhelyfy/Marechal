from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import Conflict, NotFound, PermissionDenied, ValidationFailed
from app.core.permissions import ROLE_RANK
from app.db.enums import MembershipRole
from app.db.model.org_membership import OrgMembership
from app.db.model.refresh_token import RefreshToken, RevokedReason
from app.db.model.user import User


class MemberView:
    __slots__ = ("email", "joined_at", "must_change_password", "name", "role", "user_id")

    def __init__(
        self,
        user_id: UUID,
        email: str,
        name: str | None,
        role: MembershipRole,
        joined_at: object,
        must_change_password: bool,
    ):
        self.user_id = user_id
        self.email = email
        self.name = name
        self.role = role
        self.joined_at = joined_at
        self.must_change_password = must_change_password


async def list_members(session: AsyncSession, *, org_id: UUID) -> list[MemberView]:
    rows = (
        await session.execute(
            select(User, OrgMembership)
            .join(OrgMembership, OrgMembership.user_id == User.id)
            .where(OrgMembership.org_id == org_id)
            .order_by(OrgMembership.created_at)
        )
    ).all()

    members = [
        MemberView(
            user_id=user.id,
            email=user.email,
            name=user.name,
            role=membership.role,
            joined_at=membership.created_at,
            must_change_password=user.must_change_password,
        )
        for user, membership in (row._tuple() for row in rows)
    ]
    members.sort(key=lambda m: (-ROLE_RANK[m.role], m.joined_at))
    return members


async def update_role(
    session: AsyncSession,
    *,
    actor_user_id: UUID,
    actor_role: MembershipRole,
    org_id: UUID,
    target_user_id: UUID,
    new_role: MembershipRole,
) -> MembershipRole:
    if actor_user_id == target_user_id:
        raise ValidationFailed(
            "you cannot change your own role; ask another owner", code="self_role_change"
        )

    membership = await session.scalar(
        select(OrgMembership).where(
            OrgMembership.user_id == target_user_id, OrgMembership.org_id == org_id
        )
    )
    if membership is None:
        raise NotFound("that user is not a member of this organization")

    previous = membership.role
    if previous == new_role:
        return previous

    is_owner_actor = actor_role == MembershipRole.owner
    owner_rank = ROLE_RANK[MembershipRole.owner]

    if ROLE_RANK[previous] >= owner_rank and not is_owner_actor:
        raise PermissionDenied("only an owner can change another owner's role")
    if ROLE_RANK[new_role] >= owner_rank and not is_owner_actor:
        raise PermissionDenied("only an owner can grant the owner role")

    if previous == MembershipRole.owner and new_role != MembershipRole.owner:
        await _assert_not_last_owner(session, org_id=org_id, user_id=target_user_id)

    membership.role = new_role
    return previous


async def remove_member(
    session: AsyncSession,
    *,
    actor_user_id: UUID,
    actor_role: MembershipRole,
    org_id: UUID,
    target_user_id: UUID,
) -> None:
    if actor_user_id == target_user_id:
        raise ValidationFailed("you cannot remove yourself; ask another owner", code="self_removal")

    membership = await session.scalar(
        select(OrgMembership).where(
            OrgMembership.user_id == target_user_id, OrgMembership.org_id == org_id
        )
    )
    if membership is None:
        raise NotFound("that user is not a member of this organization")

    if membership.role == MembershipRole.owner:
        if actor_role != MembershipRole.owner:
            raise PermissionDenied("only an owner can remove another owner")
        await _assert_not_last_owner(session, org_id=org_id, user_id=target_user_id)

    await session.delete(membership)
    await _revoke_org_sessions(session, user_id=target_user_id, org_id=org_id)


async def _assert_not_last_owner(session: AsyncSession, *, org_id: UUID, user_id: UUID) -> None:
    others = await session.scalar(
        select(func.count())
        .select_from(OrgMembership)
        .where(
            OrgMembership.org_id == org_id,
            OrgMembership.role == MembershipRole.owner,
            OrgMembership.user_id != user_id,
        )
    )
    if not others:
        raise Conflict(
            "an organization must keep at least one owner; promote someone else first",
            code="last_owner",
        )


async def _revoke_org_sessions(session: AsyncSession, *, user_id: UUID, org_id: UUID) -> None:
    from datetime import UTC, datetime

    from sqlalchemy import update

    await session.execute(
        update(RefreshToken)
        .where(
            RefreshToken.user_id == user_id,
            RefreshToken.org_id == org_id,
            RefreshToken.revoked_at.is_(None),
        )
        .values(revoked_at=datetime.now(UTC), revoked_reason=RevokedReason.membership_removed)
        .execution_options(synchronize_session=False)
    )
