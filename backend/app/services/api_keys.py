from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import Conflict, NotFound
from app.core.permissions import KeyScope
from app.db.enums import EnvironmentKind
from app.db.model.api_key import ApiKey
from app.db.model.environment import Environment
from app.services.provisioning import MintedKey, create_api_key


class ApiKeyView:
    __slots__ = (
        "created_at",
        "env_id",
        "env_kind",
        "id",
        "key_prefix",
        "last_used_at",
        "name",
        "permissions",
        "request_count",
        "revoked_at",
    )

    def __init__(self, key: ApiKey, env_kind: EnvironmentKind):
        self.id = key.id
        self.name = key.name
        self.env_id = key.env_id
        self.env_kind = env_kind
        self.key_prefix = key.key_prefix
        self.permissions = list(key.permissions)
        self.request_count = key.request_count
        self.last_used_at = key.last_used_at
        self.revoked_at = key.revoked_at
        self.created_at = key.created_at

    @property
    def is_active(self) -> bool:
        return self.revoked_at is None


async def list_keys(
    session: AsyncSession,
    *,
    org_id: UUID,
    kind: EnvironmentKind | None = None,
    include_revoked: bool = False,
) -> list[ApiKeyView]:
    query = (
        select(ApiKey, Environment.kind)
        .join(Environment, Environment.id == ApiKey.env_id)
        .where(ApiKey.org_id == org_id)
        .order_by(ApiKey.created_at.desc())
    )
    if kind is not None:
        query = query.where(Environment.kind == kind)
    if not include_revoked:
        query = query.where(ApiKey.revoked_at.is_(None))

    rows = (await session.execute(query)).all()
    return [ApiKeyView(key, env_kind) for key, env_kind in (row._tuple() for row in rows)]


async def mint_key(
    session: AsyncSession,
    *,
    org_id: UUID,
    kind: EnvironmentKind,
    name: str,
    scopes: list[KeyScope] | None = None,
) -> MintedKey:
    row = (
        await session.execute(
            select(Environment.id).where(Environment.org_id == org_id, Environment.kind == kind)
        )
    ).scalar_one_or_none()
    if row is None:
        raise NotFound(f"this organization has no {kind.value} environment", code="no_environment")

    return await create_api_key(
        session,
        org_id=org_id,
        env_id=row,
        env_kind=kind,
        name=name,
        permissions=[s.value for s in scopes] if scopes is not None else None,
    )


async def rename_key(session: AsyncSession, *, org_id: UUID, key_id: UUID, name: str) -> ApiKeyView:
    row = (
        await session.execute(
            select(ApiKey, Environment.kind)
            .join(Environment, Environment.id == ApiKey.env_id)
            .where(ApiKey.id == key_id, ApiKey.org_id == org_id)
        )
    ).one_or_none()
    if row is None:
        raise NotFound("no such API key")

    key, env_kind = row._tuple()
    if key.revoked_at is not None:
        raise Conflict(
            "that API key is revoked; its name is part of the audit trail",
            code="already_revoked",
        )

    key.name = name
    return ApiKeyView(key, env_kind)


async def revoke_key(session: AsyncSession, *, org_id: UUID, key_id: UUID) -> ApiKey:
    key = await session.scalar(select(ApiKey).where(ApiKey.id == key_id, ApiKey.org_id == org_id))
    if key is None:
        raise NotFound("no such API key")
    if key.revoked_at is not None:
        raise Conflict("that API key is already revoked", code="already_revoked")

    key.revoked_at = datetime.now(UTC)
    return key


async def rotate_key(
    session: AsyncSession, *, org_id: UUID, key_id: UUID
) -> tuple[MintedKey, ApiKey]:
    old = await session.scalar(select(ApiKey).where(ApiKey.id == key_id, ApiKey.org_id == org_id))
    if old is None:
        raise NotFound("no such API key")
    if old.revoked_at is not None:
        raise Conflict(
            "that API key is already revoked; create a new one instead",
            code="already_revoked",
        )

    kind = await session.scalar(select(Environment.kind).where(Environment.id == old.env_id))
    if kind is None:
        raise NotFound("that API key's environment no longer exists", code="no_environment")

    minted = await create_api_key(
        session,
        org_id=org_id,
        env_id=old.env_id,
        env_kind=kind,
        name=old.name,
        permissions=list(old.permissions),
    )
    old.revoked_at = datetime.now(UTC)
    return minted, old
