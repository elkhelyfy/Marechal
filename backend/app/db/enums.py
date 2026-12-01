from enum import StrEnum

from sqlalchemy.dialects.postgresql import ENUM


class EnvironmentKind(StrEnum):
    development = "development"
    staging = "staging"
    production = "production"


class ProcessingType(StrEnum):
    basic = "basic"
    advanced = "advanced"


class DocumentSource(StrEnum):
    upload = "upload"
    s3 = "s3"
    gcs = "gcs"
    azure = "azure"
    url = "url"


class DocumentStatus(StrEnum):
    pending = "pending"
    queued = "queued"
    parsing = "parsing"
    chunking = "chunking"
    embedding = "embedding"
    indexing = "indexing"
    done = "done"
    failed = "failed"

    @property
    def is_terminal(self) -> bool:
        return self in (DocumentStatus.done, DocumentStatus.failed)


class ChatRole(StrEnum):
    user = "user"
    assistant = "assistant"


class ChunkType(StrEnum):
    text = "text"
    table = "table"
    image_caption = "image_caption"
    visual = "visual"


class JobKind(StrEnum):
    index_upload = "index_upload"
    index_s3 = "index_s3"
    index_gcs = "index_gcs"
    index_azure = "index_azure"
    reembed_space = "reembed_space"
    promote = "promote"


class JobStatus(StrEnum):
    queued = "queued"
    running = "running"
    completed = "completed"
    completed_with_failures = "completed_with_failures"
    failed = "failed"
    cancelled = "cancelled"


class JobItemStatus(StrEnum):
    pending = "pending"
    running = "running"
    done = "done"
    failed = "failed"


class SpaceStatus(StrEnum):
    building = "building"
    active = "active"
    retired = "retired"


class MembershipRole(StrEnum):
    owner = "owner"
    admin = "admin"
    member = "member"


environment_kind_type = ENUM(EnvironmentKind, name="environment_kind", create_type=False)
processing_type_type = ENUM(ProcessingType, name="processing_type", create_type=False)
document_source_type = ENUM(DocumentSource, name="document_source", create_type=False)
document_status_type = ENUM(DocumentStatus, name="document_status", create_type=False)
chat_role_type = ENUM(ChatRole, name="chat_role", create_type=False)
chunk_type_type = ENUM(ChunkType, name="chunk_type", create_type=False)
job_kind_type = ENUM(JobKind, name="job_kind", create_type=False)
job_status_type = ENUM(JobStatus, name="job_status", create_type=False)
job_item_status_type = ENUM(JobItemStatus, name="job_item_status", create_type=False)
space_status_type = ENUM(SpaceStatus, name="space_status", create_type=False)
membership_role_type = ENUM(MembershipRole, name="membership_role", create_type=False)
