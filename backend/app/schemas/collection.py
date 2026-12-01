from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, Field

from app.db.enums import EnvironmentKind

COLLECTION_NAME_PATTERN = r"^[a-z0-9][a-z0-9_-]{0,62}$"


class CreateCollectionRequest(BaseModel):
    name: str = Field(
        pattern=COLLECTION_NAME_PATTERN,
        description="Lowercase slug, immutable once created.",
    )
    title: str | None = Field(default=None, max_length=200)
    description: str | None = Field(default=None, max_length=2000)


class EnsureCollectionRequest(BaseModel):
    title: str | None = Field(default=None, max_length=200)
    description: str | None = Field(default=None, max_length=2000)


class UpdateCollectionRequest(BaseModel):
    title: str | None = Field(default=None, max_length=200)
    description: str | None = Field(default=None, max_length=2000)


class PromoteCollectionRequest(BaseModel):
    target: EnvironmentKind


class CollectionResponse(BaseModel):
    id: UUID
    name: str
    title: str | None
    description: str | None
    parser_id: UUID | None
    document_count: int
    created_at: datetime


class CollectionListResponse(BaseModel):
    collections: list[CollectionResponse]
