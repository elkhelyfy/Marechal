from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, Field

from app.db.enums import DocumentSource, DocumentStatus, ProcessingType


class DocumentResponse(BaseModel):
    id: UUID
    collection_id: UUID
    filename: str
    mime_type: str
    size_bytes: int | None
    content_hash: str
    source: DocumentSource
    processing_type: ProcessingType
    status: DocumentStatus
    error_reason: str | None
    page_count: int | None
    custom_metadata: dict[str, Any]
    created_at: datetime
    indexed_at: datetime | None


class DocumentIndexResponse(DocumentResponse):
    job_id: UUID


class DocumentListResponse(BaseModel):
    documents: list[DocumentResponse]
    next_cursor: UUID | None


class DocumentDownloadResponse(BaseModel):
    url: str
    expires_at: datetime
    filename: str


class DocumentBatchStored(BaseModel):
    filename: str
    result: Literal["created", "duplicate"]
    document: DocumentResponse


class DocumentBatchRefused(BaseModel):
    filename: str
    error: str


class DocumentBatchUploadResponse(BaseModel):
    job_id: UUID | None
    stored: list[DocumentBatchStored]
    refused: list[DocumentBatchRefused]


class DocumentIndexBatchRequest(BaseModel):
    document_ids: list[UUID] = Field(min_length=1)
    force: bool = False


class DocumentIndexBatchSkipped(BaseModel):
    document_id: UUID
    reason: str


class DocumentIndexBatchResponse(BaseModel):
    job_id: UUID
    queued: list[UUID]
    skipped: list[DocumentIndexBatchSkipped]
