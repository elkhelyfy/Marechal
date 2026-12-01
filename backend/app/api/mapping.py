from uuid import UUID

from app.clients import s3
from app.db.model.chat import ChatMessage
from app.db.model.document import Document
from app.db.model.job import Job, JobItem
from app.schemas.chat import ChatDetailResponse, ChatMessageResponse, ChatResponse
from app.schemas.collection import CollectionResponse
from app.schemas.document import DocumentIndexResponse, DocumentResponse
from app.schemas.job import JobDetailResponse, JobItemResponse, JobResponse
from app.schemas.query import CitationResponse, QueryResponse, SourceResponse
from app.services.chats import ChatView
from app.services.collections import CollectionView
from app.services.query import QueryResult


def chat_response(view: ChatView) -> ChatResponse:
    return ChatResponse(
        id=view.id,
        title=view.title,
        collection=view.collection_name,
        message_count=view.message_count,
        created_at=view.created_at,
        updated_at=view.updated_at,
    )


def chat_message_response(message: ChatMessage) -> ChatMessageResponse:
    return ChatMessageResponse(
        id=message.id,
        role=message.role,
        content=message.content,
        refused=message.refused,
        payload=message.payload,
        created_at=message.created_at,
    )


def chat_detail_response(view: ChatView, messages: list[ChatMessage]) -> ChatDetailResponse:
    return ChatDetailResponse(
        id=view.id,
        title=view.title,
        collection=view.collection_name,
        message_count=view.message_count,
        created_at=view.created_at,
        updated_at=view.updated_at,
        messages=[chat_message_response(m) for m in messages],
    )


def collection_response(view: CollectionView) -> CollectionResponse:
    return CollectionResponse(
        id=view.id,
        name=view.name,
        title=view.title,
        description=view.description,
        parser_id=view.parser_id,
        document_count=view.document_count,
        created_at=view.created_at,
    )


def document_response(document: Document) -> DocumentResponse:
    return DocumentResponse(
        id=document.id,
        collection_id=document.collection_id,
        filename=document.filename,
        mime_type=document.mime_type,
        size_bytes=document.size_bytes,
        content_hash=document.content_hash,
        source=document.source,
        processing_type=document.processing_type,
        status=document.status,
        error_reason=document.error_reason,
        page_count=document.page_count,
        custom_metadata=document.custom_metadata,
        created_at=document.created_at,
        indexed_at=document.indexed_at,
    )


def document_index_response(document: Document, job_id: UUID) -> DocumentIndexResponse:
    return DocumentIndexResponse(
        **document_response(document).model_dump(),
        job_id=job_id,
    )


def job_response(job: Job) -> JobResponse:
    return JobResponse(
        id=job.id,
        collection_id=job.collection_id,
        kind=job.kind,
        status=job.status,
        processing_type=job.processing_type,
        progress_message=job.progress_message,
        files_total=job.files_total,
        files_indexed=job.files_indexed,
        files_failed=job.files_failed,
        files_partial=job.files_partial,
        error_reason=job.error_reason,
        created_at=job.created_at,
        started_at=job.started_at,
        finished_at=job.finished_at,
    )


def job_detail_response(job: Job, items: list[JobItem]) -> JobDetailResponse:
    return JobDetailResponse(
        **job_response(job).model_dump(),
        items=[
            JobItemResponse(
                id=item.id,
                document_id=item.document_id,
                source_ref=item.source_ref,
                status=item.status,
                error_reason=item.error_reason,
                attempts=item.attempts,
                started_at=item.started_at,
                finished_at=item.finished_at,
            )
            for item in items
        ],
    )


def _image_url(source) -> str | None:
    if source.chunk_type != "image_caption":
        return None

    figure_key = getattr(source, "figure_key", None)
    if figure_key:
        return s3.presigned_get_url(figure_key, filename=source.filename, inline=True)

    if source.mime_type.startswith("image/"):
        return s3.presigned_get_url(source.storage_key, filename=source.filename, inline=True)

    return None


def query_response(result: QueryResult) -> QueryResponse:
    return QueryResponse(
        question=result.question,
        answer=result.answer,
        refused=result.refused,
        citations=[
            CitationResponse(
                position=c.position,
                chunk_id=c.chunk_id,
                document_id=c.document_id,
                filename=c.filename,
                page_number=c.page_number,
            )
            for c in result.citations
        ],
        sources=[
            SourceResponse(
                position=s.position,
                chunk_id=s.chunk_id,
                document_id=s.document_id,
                filename=s.filename,
                page_number=s.page_number,
                chunk_index=s.chunk_index,
                text=s.text,
                score=s.score,
                dense_rank=s.dense_rank,
                lexical_rank=s.lexical_rank,
                image_rank=s.image_rank,
                cited=s.cited,
                chunk_type=s.chunk_type,
                mime_type=s.mime_type,
                image_url=_image_url(s),
            )
            for s in result.sources
        ],
        model=result.model,
        latency_ms=result.latency_ms,
        cached=result.cached,
        grounding=result.grounding,
    )
