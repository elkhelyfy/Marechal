from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import AuthenticationError
from app.core.permissions import Permission, permissions_for
from app.core.security import decode_access_token
from app.db.enums import MembershipRole
from app.db.model.org_membership import OrgMembership
from app.db.model.user import User


@dataclass(frozen=True, slots=True)
class AuthPrincipal:
    user_id: UUID
    email: str
    org_id: UUID
    role: MembershipRole
    permissions: frozenset[Permission]
    must_change_password: bool

    def has(self, permission: Permission) -> bool:
        return permission in self.permissions

    def require(self, permission: Permission) -> None:
        from app.core.exceptions import PermissionDenied

        if not self.has(permission):
            raise PermissionDenied(f"this action requires {permission.value}")


async def principal_from_token(session: AsyncSession, token: str) -> AuthPrincipal:
    user_id, org_id = decode_access_token(token)

    row = (
        await session.execute(
            select(User, OrgMembership)
            .join(OrgMembership, OrgMembership.user_id == User.id)
            .where(User.id == user_id, OrgMembership.org_id == org_id)
        )
    ).one_or_none()

    if row is None:
        raise AuthenticationError("session is no longer valid")

    user, membership = row._tuple()
    permissions = permissions_for(membership.role)
    if not permissions:
        raise AuthenticationError(f"role {membership.role} carries no permissions")

    return AuthPrincipal(
        user_id=user.id,
        email=user.email,
        org_id=org_id,
        role=membership.role,
        permissions=permissions,
        must_change_password=user.must_change_password,
    )
