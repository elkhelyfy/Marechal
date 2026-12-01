from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

from app.core.security import MIN_PASSWORD_LENGTH
from app.db.enums import EnvironmentKind, MembershipRole

_MAX_PASSWORD_LENGTH = 256

Password = Field(min_length=MIN_PASSWORD_LENGTH, max_length=_MAX_PASSWORD_LENGTH)


def _reject_whitespace_only(value: str) -> str:
    if not value.strip():
        raise ValueError("must not be entirely whitespace")
    return value


class SignupRequest(BaseModel):
    email: EmailStr
    password: str = Password
    org_name: str | None = Field(default=None, min_length=1, max_length=200)
    name: str | None = Field(default=None, max_length=200)

    _check_password = field_validator("password")(_reject_whitespace_only)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(max_length=_MAX_PASSWORD_LENGTH)
    org_id: UUID | None = None


class RefreshRequest(BaseModel):
    refresh_token: str = Field(min_length=1)


class LogoutRequest(BaseModel):
    refresh_token: str = Field(min_length=1)
    all_sessions: bool = False


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(max_length=_MAX_PASSWORD_LENGTH)
    new_password: str = Password

    _check_new = field_validator("new_password")(_reject_whitespace_only)


class SwitchOrgRequest(BaseModel):
    org_id: UUID


class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_at: datetime
    org_id: UUID


class UserResponse(BaseModel):
    id: UUID
    email: EmailStr
    name: str | None
    must_change_password: bool
    created_at: datetime
    last_login_at: datetime | None


class MintedKeyResponse(BaseModel):
    model_config = ConfigDict(json_schema_extra={"secret": True})

    key_id: UUID
    environment: EnvironmentKind
    key_prefix: str
    api_key: str


class SignupResponse(BaseModel):
    user: UserResponse
    org_id: UUID
    org_name: str
    tokens: TokenResponse


class MembershipResponse(BaseModel):
    org_id: UUID
    role: MembershipRole
    joined_at: datetime


class MeResponse(BaseModel):
    user: UserResponse
    org_id: UUID
    org_name: str
    role: MembershipRole
    permissions: list[str]
    organizations: list[MembershipResponse]
