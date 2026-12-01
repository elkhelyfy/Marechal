from dataclasses import dataclass
from typing import Protocol, runtime_checkable
from uuid import UUID

from app.core.sessions import AuthPrincipal
from app.db.enums import EnvironmentKind


@runtime_checkable
class Scope(Protocol):
    @property
    def org_id(self) -> UUID: ...

    @property
    def env_id(self) -> UUID: ...

    @property
    def kind(self) -> EnvironmentKind: ...


@dataclass(frozen=True, slots=True)
class EnvScope:
    org_id: UUID
    env_id: UUID
    kind: EnvironmentKind
    principal: AuthPrincipal
