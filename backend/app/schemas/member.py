from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, EmailStr, Field

from app.db.enums import MembershipRole
from app.schemas.auth import UserResponse


class ProvisionUserRequest(BaseModel):
    email: EmailStr
    role: MembershipRole = MembershipRole.member
    name: str | None = Field(default=None, max_length=200)


class ProvisionUserResponse(BaseModel):
    user: UserResponse
    role: MembershipRole
    default_password: str | None = None


class UpdateRoleRequest(BaseModel):
    role: MembershipRole


class MemberResponse(BaseModel):
    user_id: UUID
    email: EmailStr
    name: str | None
    role: MembershipRole
    joined_at: datetime
    must_change_password: bool


class MemberListResponse(BaseModel):
    members: list[MemberResponse]
