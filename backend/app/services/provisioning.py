from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.exceptions import Conflict, PermissionDenied
from app.core.permissions import ROLE_RANK
from app.core.security import generate_password, hash_password, mint_api_key
from app.db.enums import EnvironmentKind, MembershipRole
from app.db.model.api_key import ApiKey
from app.db.model.environment import Environment
from app.db.model.org_membership import OrgMembership
from app.db.model.organization import Organization
from app.db.model.user import User


class MintedKey:
    __slots__ = ("env_kind", "full_key", "key_id", "key_prefix")

    def __init__(self, key_id: UUID, env_kind: EnvironmentKind, full_key: str, key_prefix: str):
        self.key_id = key_id
        self.env_kind = env_kind
        self.full_key = full_key
        self.key_prefix = key_prefix


async def sign_up(
    session: AsyncSession,
    *,
    email: str,
    password: str,
    org_name: str | None = None,
    name: str | None = None,
) -> tuple[User, Organization]:
    existing = await session.scalar(select(User.id).where(User.email == email))
    if existing is not None:
        raise Conflict("an account with that email already exists", code="email_taken")

    user = User(
        email=email,
        name=name,
        password_hash=hash_password(password),
        must_change_password=False,
    )
    org = Organization(name=org_name or email)
    session.add_all([user, org])
    await session.flush()

    session.add(OrgMembership(user_id=user.id, org_id=org.id, role=MembershipRole.owner))
    session.add_all([Environment(org_id=org.id, kind=kind) for kind in EnvironmentKind])
    await session.flush()

    return user, org


async def provision_user(
    session: AsyncSession,
    *,
    actor_role: MembershipRole,
    org_id: UUID,
    email: str,
    role: MembershipRole,
    name: str | None = None,
) -> tuple[User, str | None]:
    if ROLE_RANK[role] >= ROLE_RANK[MembershipRole.owner] and actor_role != MembershipRole.owner:
        raise PermissionDenied("only an owner can grant the owner role")

    user = await session.scalar(select(User).where(User.email == email))
    default_password: str | None = None

    if user is None:
        default_password = generate_password(settings.default_password_length)
        user = User(
            email=email,
            name=name,
            password_hash=hash_password(default_password),
            must_change_password=True,
        )
        session.add(user)
        await session.flush()
    else:
        already = await session.scalar(
            select(OrgMembership.role).where(
                OrgMembership.user_id == user.id, OrgMembership.org_id == org_id
            )
        )
        if already is not None:
            raise Conflict("that user is already a member of this organization")

    session.add(OrgMembership(user_id=user.id, org_id=org_id, role=role))
    try:
        await session.flush()
    except IntegrityError as exc:
        raise Conflict("that user is already a member of this organization") from exc

    return user, default_password


async def create_api_key(
    session: AsyncSession,
    *,
    org_id: UUID,
    env_id: UUID,
    env_kind: EnvironmentKind,
    name: str = "default",
    permissions: list[str] | None = None,
) -> MintedKey:
    full_key, key_prefix, key_hash = mint_api_key(env_kind.value)
    key = ApiKey(
        org_id=org_id,
        env_id=env_id,
        name=name,
        key_prefix=key_prefix,
        key_hash=key_hash,
        **({"permissions": permissions} if permissions is not None else {}),
    )
    session.add(key)
    await session.flush()
    return MintedKey(key_id=key.id, env_kind=env_kind, full_key=full_key, key_prefix=key_prefix)


async def touch_last_login(session: AsyncSession, user: User) -> None:
    user.last_login_at = datetime.now(UTC)
