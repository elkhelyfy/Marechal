from datetime import datetime
from uuid import UUID

from pydantic import BaseModel

from app.db.enums import DocumentStatus, ProcessingType


class WorkerStatusResponse(BaseModel):
    alive: bool
    reachable: bool
    queue_depth: int | None
    detail: str | None


class ActiveDocument(BaseModel):
    id: UUID
    collection_name: str
    filename: str
    status: DocumentStatus
    processing_type: ProcessingType
    created_at: datetime


class IngestActivityResponse(BaseModel):
    documents: list[ActiveDocument]
    worker: WorkerStatusResponse
