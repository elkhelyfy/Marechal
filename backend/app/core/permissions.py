from enum import StrEnum
from typing import Final

from app.db.enums import MembershipRole


class Permission(StrEnum):
    org_read = "org:read"
    org_update = "org:update"
    org_delete = "org:delete"

    member_read = "member:read"
    member_invite = "member:invite"
    member_update_role = "member:update_role"
    member_remove = "member:remove"

    key_read = "key:read"
    key_create = "key:create"
    key_update = "key:update"
    key_revoke = "key:revoke"

    collection_read = "collection:read"
    collection_create = "collection:create"
    collection_update = "collection:update"
    collection_delete = "collection:delete"

    document_read = "document:read"
    document_write = "document:write"
    document_delete = "document:delete"

    query_execute = "query:execute"

    job_read = "job:read"
    job_cancel = "job:cancel"

    eval_read = "eval:read"
    eval_write = "eval:write"

    env_promote = "env:promote"


class KeyScope(StrEnum):
    query = "query"

    index = "index"

    manage = "manage"


DEFAULT_KEY_SCOPES: Final[tuple[KeyScope, ...]] = (KeyScope.query, KeyScope.index)


_MEMBER: Final[frozenset[Permission]] = frozenset(
    {
        Permission.org_read,
        Permission.member_read,
        Permission.collection_read,
        Permission.document_read,
        Permission.document_write,
        Permission.query_execute,
        Permission.job_read,
        Permission.eval_read,
    }
)

_ADMIN: Final[frozenset[Permission]] = _MEMBER | {
    Permission.member_invite,
    Permission.member_update_role,
    Permission.member_remove,
    Permission.key_read,
    Permission.key_create,
    Permission.key_update,
    Permission.key_revoke,
    Permission.collection_create,
    Permission.collection_update,
    Permission.collection_delete,
    Permission.document_delete,
    Permission.job_cancel,
    Permission.eval_write,
    Permission.env_promote,
}

_OWNER: Final[frozenset[Permission]] = frozenset(Permission)


ROLE_PERMISSIONS: Final[dict[MembershipRole, frozenset[Permission]]] = {
    MembershipRole.member: _MEMBER,
    MembershipRole.admin: _ADMIN,
    MembershipRole.owner: _OWNER,
}

ROLE_RANK: Final[dict[MembershipRole, int]] = {
    MembershipRole.member: 0,
    MembershipRole.admin: 1,
    MembershipRole.owner: 2,
}


def permissions_for(role: MembershipRole) -> frozenset[Permission]:
    return ROLE_PERMISSIONS.get(role, frozenset())
