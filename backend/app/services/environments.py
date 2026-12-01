from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import NotFound
from app.db.enums import EnvironmentKind
from app.db.model.environment import Environment

_KIND_ORDER = {
    EnvironmentKind.development: 0,
    EnvironmentKind.staging: 1,
    EnvironmentKind.production: 2,
}


async def list_environments(session: AsyncSession, *, org_id: UUID) -> list[Environment]:
    rows = (
        await session.execute(select(Environment).where(Environment.org_id == org_id))
    ).scalars()
    return sorted(rows, key=lambda e: _KIND_ORDER.get(e.kind, len(_KIND_ORDER)))


async def resolve_env_id(session: AsyncSession, *, org_id: UUID, kind: EnvironmentKind) -> UUID:
    env_id = await session.scalar(
        select(Environment.id).where(Environment.org_id == org_id, Environment.kind == kind)
    )
    if env_id is None:
        raise NotFound(f"this organization has no {kind.value} environment", code="no_environment")
    return env_id
