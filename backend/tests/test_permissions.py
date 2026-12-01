import pytest

from app.core.permissions import (
    DEFAULT_KEY_SCOPES,
    ROLE_PERMISSIONS,
    ROLE_RANK,
    KeyScope,
    Permission,
    permissions_for,
)
from app.db.enums import MembershipRole
from app.db.model.api_key import ApiKey


def test_every_role_in_the_database_enum_has_a_permission_set() -> None:
    assert set(ROLE_PERMISSIONS) == set(MembershipRole)


def test_every_role_is_ranked() -> None:
    assert set(ROLE_RANK) == set(MembershipRole)


def test_owner_holds_every_permission() -> None:
    assert permissions_for(MembershipRole.owner) == frozenset(Permission)


def test_roles_are_strictly_nested() -> None:
    member = permissions_for(MembershipRole.member)
    admin = permissions_for(MembershipRole.admin)
    owner = permissions_for(MembershipRole.owner)

    assert member < admin, "member must be a strict subset of admin"
    assert admin < owner, "admin must be a strict subset of owner"


def test_rank_order_matches_permission_containment() -> None:
    by_rank = sorted(MembershipRole, key=lambda r: ROLE_RANK[r])
    for lower, higher in zip(by_rank, by_rank[1:], strict=False):
        assert permissions_for(lower) <= permissions_for(higher), (
            f"{lower} outranks {higher} by permissions but not by ROLE_RANK"
        )


@pytest.mark.parametrize(
    "permission",
    [
        Permission.org_delete,
        Permission.org_update,
    ],
)
def test_only_owner_can_change_the_organization(permission: Permission) -> None:
    assert not permissions_for(MembershipRole.admin).issuperset({permission})
    assert not permissions_for(MembershipRole.member).issuperset({permission})
    assert permissions_for(MembershipRole.owner).issuperset({permission})


@pytest.mark.parametrize(
    "permission",
    [
        Permission.key_read,
        Permission.key_create,
        Permission.key_update,
        Permission.key_revoke,
    ],
)
def test_members_cannot_touch_api_keys(permission: Permission) -> None:
    assert permission not in permissions_for(MembershipRole.member)
    assert permission in permissions_for(MembershipRole.admin)


def test_members_cannot_delete_or_promote() -> None:
    member = permissions_for(MembershipRole.member)
    assert Permission.document_delete not in member
    assert Permission.collection_delete not in member
    assert Permission.env_promote not in member


def test_members_can_read_and_contribute() -> None:
    member = permissions_for(MembershipRole.member)
    assert Permission.collection_read in member
    assert Permission.document_read in member
    assert Permission.document_write in member
    assert Permission.query_execute in member


def test_unknown_role_fails_closed() -> None:
    assert permissions_for("not-a-role") == frozenset()


def test_permission_values_are_unique_and_namespaced() -> None:
    values = [p.value for p in Permission]
    assert len(values) == len(set(values))
    assert all(":" in v for v in values), "expected resource:verb"


def _column_default_scopes() -> set[str]:
    raw = ApiKey.__table__.c.permissions.server_default.arg.text
    return {part.strip() for part in raw.strip("'{} ").split(",") if part.strip()}


def test_default_key_scopes_match_the_column_server_default() -> None:
    assert {s.value for s in DEFAULT_KEY_SCOPES} == _column_default_scopes()


def test_manage_is_not_granted_by_default() -> None:
    assert KeyScope.manage not in DEFAULT_KEY_SCOPES
    assert KeyScope.manage.value not in _column_default_scopes()


def test_key_scope_values_are_bare_tokens() -> None:
    values = [s.value for s in KeyScope]
    assert len(values) == len(set(values))
    assert all(":" not in v for v in values), "key scopes are bare tokens, not resource:verb"


def test_the_two_vocabularies_do_not_overlap() -> None:
    assert not ({s.value for s in KeyScope} & {p.value for p in Permission})
