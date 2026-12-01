from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, Field

from app.db.enums import JobItemStatus, JobKind, JobStatus, ProcessingType


class JobItemResponse(BaseModel):
    id: UUID
    document_id: UUID | None
    source_ref: str
    status: JobItemStatus
    error_reason: str | None
    attempts: int
    started_at: datetime | None
    finished_at: datetime | None


class JobResponse(BaseModel):
    id: UUID
    collection_id: UUID | None
    kind: JobKind
    status: JobStatus
    processing_type: ProcessingType | None
    progress_message: str | None
    files_total: int
    files_indexed: int
    files_failed: int
    files_partial: int
    error_reason: str | None
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None


class JobDetailResponse(JobResponse):
    items: list[JobItemResponse]


class JobListResponse(BaseModel):
    jobs: list[JobResponse]
    next_cursor: UUID | None = Field(
        default=None, description="Pass as `cursor` for the next page. Null on the last."
    )
