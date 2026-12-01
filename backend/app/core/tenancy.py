from dataclasses import dataclass, field
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import AuthenticationError, PermissionDenied
from app.core.security import api_key_prefix_of, compare_digest, hash_api_key
from app.db.enums import EnvironmentKind
from app.db.model.api_key import ApiKey
from app.db.model.environment import Environment


@dataclass(frozen=True, slots=True)
class TenantContext:
    org_id: UUID
    env_id: UUID
    kind: EnvironmentKind
    permissions: frozenset[str] = field(default_factory=frozenset)
    api_key_id: UUID | None = None

    def require(self, permission: str) -> None:
        if permission not in self.permissions:
            raise PermissionDenied(f"this API key lacks the '{permission}' permission")


async def resolve_api_key(session: AsyncSession, presented_key: str) -> TenantContext:
    prefix = api_key_prefix_of(presented_key)
    if prefix is None:
        raise AuthenticationError("invalid API key")

    presented_hash = hash_api_key(presented_key)

    candidates = await session.execute(
        select(ApiKey, Environment.kind)
        .join(Environment, ApiKey.env_id == Environment.id)
        .where(ApiKey.key_prefix == prefix, ApiKey.revoked_at.is_(None))
    )

    for key, kind in candidates:
        if compare_digest(key.key_hash, presented_hash):
            return TenantContext(
                org_id=key.org_id,
                env_id=key.env_id,
                kind=kind,
                permissions=frozenset(key.permissions),
                api_key_id=key.id,
            )

    raise AuthenticationError("invalid API key")
