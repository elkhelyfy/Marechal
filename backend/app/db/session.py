from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.clients.pg import SessionLocal

TENANT_GUC = "app.env_id"
PROMOTION_GUC = "app.promote_env_id"

_SET_TENANT = text(f"SELECT set_config('{TENANT_GUC}', :env_id, true)")
_GET_TENANT = text(f"SELECT nullif(current_setting('{TENANT_GUC}', true), '')")
_SET_PROMOTION = text(f"SELECT set_config('{PROMOTION_GUC}', :env_id, true)")


async def set_tenant(session: AsyncSession, env_id: UUID) -> None:
    if not session.in_transaction():
        await session.begin()
    await session.execute(_SET_TENANT, {"env_id": str(env_id)})


async def set_promotion_target(session: AsyncSession, env_id: UUID | None) -> None:
    await session.execute(_SET_PROMOTION, {"env_id": str(env_id) if env_id else ""})


async def current_tenant(session: AsyncSession) -> UUID | None:
    value = await session.scalar(_GET_TENANT)
    return UUID(value) if value else None


@asynccontextmanager
async def tenant_session(env_id: UUID) -> AsyncIterator[AsyncSession]:
    async with SessionLocal() as session:
        async with session.begin():
            await set_tenant(session, env_id)
            yield session


@asynccontextmanager
async def management_session() -> AsyncIterator[AsyncSession]:
    async with SessionLocal() as session:
        async with session.begin():
            yield session
