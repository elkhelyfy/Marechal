from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, Field

from app.core.permissions import DEFAULT_KEY_SCOPES, KeyScope
from app.db.enums import EnvironmentKind


class CreateApiKeyRequest(BaseModel):
    env: EnvironmentKind
    name: str = Field(default="default", min_length=1, max_length=200)
    scopes: list[KeyScope] = Field(default_factory=lambda: list(DEFAULT_KEY_SCOPES))


class RenameApiKeyRequest(BaseModel):
    name: str = Field(min_length=1, max_length=200)


class ApiKeyResponse(BaseModel):
    id: UUID
    name: str
    env_id: UUID
    env: EnvironmentKind
    key_prefix: str
    scopes: list[str]
    request_count: int
    last_used_at: datetime | None
    revoked_at: datetime | None
    created_at: datetime
    is_active: bool


class ApiKeyListResponse(BaseModel):
    keys: list[ApiKeyResponse]


class RotatedKeyResponse(BaseModel):
    key_id: UUID
    env: EnvironmentKind
    key_prefix: str
    api_key: str
    revoked_key_id: UUID
