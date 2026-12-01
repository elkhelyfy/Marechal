from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import Depends, Header, Query, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from app.clients.pg import SessionLocal
from app.core.exceptions import AuthenticationError, PasswordChangeRequired, PermissionDenied
from app.core.permissions import KeyScope, Permission
from app.core.scope import EnvScope
from app.core.sessions import AuthPrincipal, principal_from_token
from app.core.tenancy import TenantContext, resolve_api_key
from app.db.enums import EnvironmentKind
from app.db.session import set_tenant
from app.services import environments, idempotency

_bearer = HTTPBearer(auto_error=False, description="Access token, or a data-plane API key")

BearerDep = Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)]


async def get_session() -> AsyncIterator[AsyncSession]:
    async with SessionLocal() as session:
        async with session.begin():
            yield session


SessionDep = Annotated[AsyncSession, Depends(get_session)]


def _require_credentials(credentials: HTTPAuthorizationCredentials | None) -> str:
    if credentials is None or not credentials.credentials:
        raise AuthenticationError("missing bearer token", code="missing_credentials")
    return credentials.credentials


async def get_provisional_principal(session: SessionDep, credentials: BearerDep) -> AuthPrincipal:
    return await principal_from_token(session, _require_credentials(credentials))


ProvisionalPrincipalDep = Annotated[AuthPrincipal, Depends(get_provisional_principal)]


async def get_principal(principal: ProvisionalPrincipalDep) -> AuthPrincipal:
    if principal.must_change_password:
        raise PasswordChangeRequired(
            "this account must change its password before continuing",
        )
    return principal


PrincipalDep = Annotated[AuthPrincipal, Depends(get_principal)]


def Requires(*permissions: Permission) -> Depends:

    async def check(principal: PrincipalDep) -> None:
        missing = [p for p in permissions if not principal.has(p)]
        if missing:
            need = ", ".join(p.value for p in missing)
            raise PermissionDenied(f"this action requires: {need}")

    return Depends(check)


async def get_env_scope(
    session: SessionDep,
    principal: PrincipalDep,
    env: Annotated[
        EnvironmentKind,
        Query(description="Which of the organization's three environments to act in."),
    ],
) -> EnvScope:
    env_id = await environments.resolve_env_id(session, org_id=principal.org_id, kind=env)
    await set_tenant(session, env_id)
    return EnvScope(org_id=principal.org_id, env_id=env_id, kind=env, principal=principal)


EnvScopeDep = Annotated[EnvScope, Depends(get_env_scope)]


async def get_tenant_context(session: SessionDep, credentials: BearerDep) -> TenantContext:
    ctx = await resolve_api_key(session, _require_credentials(credentials))
    await set_tenant(session, ctx.env_id)
    return ctx


TenantDep = Annotated[TenantContext, Depends(get_tenant_context)]


def RequiresKeyScope(*scopes: KeyScope) -> Depends:

    async def check(ctx: TenantDep) -> None:
        for scope in scopes:
            ctx.require(scope)

    return Depends(check)


async def get_idempotency(
    request: Request,
    idempotency_key: Annotated[
        str | None,
        Header(
            alias="Idempotency-Key",
            max_length=idempotency.MAX_KEY_LENGTH,
            description="A value you generate. A retry carrying the same one replays the "
            "first response instead of doing the work again.",
        ),
    ] = None,
) -> idempotency.IdempotencyContext:
    body = await request.body()
    return idempotency.IdempotencyContext(
        key=idempotency_key,
        request_hash=idempotency.fingerprint(
            request.method, request.url.path, request.url.query, body
        ),
    )


IdempotencyDep = Annotated[idempotency.IdempotencyContext, Depends(get_idempotency)]


def client_ip(request: Request) -> str | None:
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else None
