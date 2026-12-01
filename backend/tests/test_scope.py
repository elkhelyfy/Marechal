import inspect
from uuid import uuid4

import pytest
from httpx import AsyncClient

from app.core.permissions import DEFAULT_KEY_SCOPES, permissions_for
from app.core.scope import EnvScope, Scope
from app.core.sessions import AuthPrincipal
from app.core.tenancy import TenantContext, resolve_api_key
from app.db.enums import EnvironmentKind, MembershipRole
from app.services import collections, documents, ingestion, query

V1 = "/v1"

TENANT_SCOPED_SERVICES = (collections, documents, ingestion, query)


def test_tenant_context_satisfies_scope() -> None:
    ctx = TenantContext(
        org_id=uuid4(),
        env_id=uuid4(),
        kind=EnvironmentKind.production,
        permissions=frozenset(s.value for s in DEFAULT_KEY_SCOPES),
        api_key_id=uuid4(),
    )
    assert isinstance(ctx, Scope)


def test_env_scope_satisfies_scope() -> None:
    org_id = uuid4()
    scope = EnvScope(
        org_id=org_id,
        env_id=uuid4(),
        kind=EnvironmentKind.staging,
        principal=AuthPrincipal(
            user_id=uuid4(),
            email="owner@example.com",
            org_id=org_id,
            role=MembershipRole.owner,
            permissions=permissions_for(MembershipRole.owner),
            must_change_password=False,
        ),
    )
    assert isinstance(scope, Scope)


def test_scope_does_not_expose_permissions_or_principal() -> None:
    required = set(getattr(Scope, "__protocol_attrs__", ()))
    assert required == {"org_id", "env_id", "kind"}


def _scope_annotated_functions():
    for module in TENANT_SCOPED_SERVICES:
        for name, fn in vars(module).items():
            if name.startswith("_") or not inspect.isfunction(fn):
                continue
            if fn.__module__ != module.__name__:
                continue
            parameter = inspect.signature(fn).parameters.get("scope")
            if parameter is not None:
                yield f"{module.__name__}.{name}", parameter.annotation


def test_services_are_typed_against_the_protocol_not_env_scope() -> None:
    wrong = [
        f"{label}: {annotation!r}"
        for label, annotation in _scope_annotated_functions()
        if annotation is not Scope and annotation != "Scope"
    ]
    assert not wrong, "these take a scope but not the protocol: " + ", ".join(wrong)


def test_the_scan_actually_found_something() -> None:
    assert len(list(_scope_annotated_functions())) >= 10


@pytest.mark.parametrize(
    "env",
    [EnvironmentKind.development, EnvironmentKind.staging, EnvironmentKind.production],
)
async def test_resolve_api_key_reports_the_environment_kind(
    client: AsyncClient, db_clean, db_session, env: EnvironmentKind
) -> None:
    signup = await client.post(
        f"{V1}/auth/signup",
        json={
            "email": "owner@example.com",
            "password": "correct-horse-battery",
            "org_name": "Acme Consulting",
            "name": "Owner",
        },
    )
    assert signup.status_code == 201, signup.text
    token = signup.json()["tokens"]["access_token"]
    auth = {"Authorization": f"Bearer {token}"}

    minted = await client.post(f"{V1}/keys", json={"env": env.value}, headers=auth)
    assert minted.status_code == 201, minted.text

    listed = await client.get(f"{V1}/environments", headers=auth)
    expected_env_id = next(e["id"] for e in listed.json()["environments"] if e["kind"] == env.value)

    ctx = await resolve_api_key(db_session, minted.json()["api_key"])

    assert ctx.kind is env
    assert str(ctx.env_id) == expected_env_id, "the join resolved the wrong environment row"
    assert isinstance(ctx, Scope)
