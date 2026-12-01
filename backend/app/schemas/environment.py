from datetime import datetime
from uuid import UUID

from pydantic import BaseModel

from app.db.enums import EnvironmentKind


class EnvironmentResponse(BaseModel):
    id: UUID
    kind: EnvironmentKind
    created_at: datetime


class EnvironmentListResponse(BaseModel):
    environments: list[EnvironmentResponse]
