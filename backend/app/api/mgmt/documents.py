from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, File, Form, Query, Response, UploadFile, status

from app.api.deps import EnvScopeDep, Requires, SessionDep
from app.api.forms import parse_metadata as _parse_metadata
from app.api.mapping import document_index_response
from app.api.mapping import document_response as _response
from app.core.config import settings
from app.core.exceptions import ValidationFailed
from app.core.permissions import Permission
from app.db.enums import ProcessingType
from app.schemas.document import (
    DocumentBatchRefused,
    DocumentBatchStored,
    DocumentBatchUploadResponse,
    DocumentDownloadResponse,
    DocumentIndexBatchRequest,
    DocumentIndexBatchResponse,
    DocumentIndexBatchSkipped,
    DocumentIndexResponse,
    DocumentListResponse,
    DocumentResponse,
)
from app.services import documents as documents_service
from app.services import ingestion as ingestion_service
from app.services.documents import DEFAULT_PAGE_SIZE, MAX_PAGE_SIZE

router = APIRouter(prefix="/collections/{collection_name}/documents", tags=["documents"])


@router.post(
    "",
    response_model=DocumentResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Requires(Permission.document_write)],
)
async def upload_document(
    collection_name: str,
    session: SessionDep,
    scope: EnvScopeDep,
    response: Response,
    file: Annotated[UploadFile, File(description="The file to ingest.")],
    processing_type: Annotated[
        ProcessingType,
        Form(description="How much the ingest may spend. Required — never defaulted."),
    ],
    metadata: Annotated[
        str | None,
        Form(description="Optional JSON object stored verbatim on the document."),
    ] = None,
) -> DocumentResponse:
    document, created = await documents_service.upload_document(
        session,
        scope,
        collection_name=collection_name,
        stream=file.file,
        filename=file.filename or "",
        processing_type=processing_type,
        custom_metadata=_parse_metadata(metadata),
    )
    if not created:
        response.status_code = status.HTTP_200_OK
    return _response(document)


@router.post(
    "/batch",
    response_model=DocumentBatchUploadResponse,
    status_code=status.HTTP_202_ACCEPTED,
    dependencies=[Requires(Permission.document_write)],
)
async def upload_documents_batch(
    collection_name: str,
    session: SessionDep,
    scope: EnvScopeDep,
    files: Annotated[
        list[UploadFile],
        File(description="Every file to ingest, one form part each."),
    ],
    processing_type: Annotated[
        ProcessingType,
        Form(description="How much the ingest may spend. Applied to every file."),
    ],
    metadata: Annotated[
        str | None,
        Form(description="Optional JSON object stored verbatim on every created document."),
    ] = None,
) -> DocumentBatchUploadResponse:
    if len(files) > settings.max_batch_files:
        raise ValidationFailed(
            f"a batch takes at most {settings.max_batch_files} files; send more batches "
            "or per-file requests followed by /index-batch",
            code="batch_too_large",
        )

    outcomes = await documents_service.upload_documents_batch(
        session,
        scope,
        collection_name=collection_name,
        files=[(f.filename or "", f.file) for f in files],
        processing_type=processing_type,
        custom_metadata=_parse_metadata(metadata),
    )
    stored = [o for o in outcomes if o.document is not None]

    job_id = None
    if stored:
        try:
            job, _, _ = await ingestion_service.enqueue_index_batch(
                session,
                scope,
                collection_name=collection_name,
                document_ids=[o.document.id for o in stored],
            )
            job_id = job.id
        except ValidationFailed:
            pass

    return DocumentBatchUploadResponse(
        job_id=job_id,
        stored=[
            DocumentBatchStored(
                filename=o.filename,
                result="created" if o.created else "duplicate",
                document=_response(o.document),
            )
            for o in stored
        ],
        refused=[
            DocumentBatchRefused(filename=o.filename, error=o.error or "")
            for o in outcomes
            if o.error
        ],
    )


@router.post(
    "/index-batch",
    response_model=DocumentIndexBatchResponse,
    status_code=status.HTTP_202_ACCEPTED,
    dependencies=[Requires(Permission.document_write)],
)
async def index_documents_batch(
    collection_name: str,
    payload: DocumentIndexBatchRequest,
    session: SessionDep,
    scope: EnvScopeDep,
) -> DocumentIndexBatchResponse:
    job, queued, rejections = await ingestion_service.enqueue_index_batch(
        session,
        scope,
        collection_name=collection_name,
        document_ids=payload.document_ids,
        force=payload.force,
    )
    return DocumentIndexBatchResponse(
        job_id=job.id,
        queued=[d.id for d in queued],
        skipped=[
            DocumentIndexBatchSkipped(document_id=r.document_id, reason=r.reason)
            for r in rejections
        ],
    )


@router.post(
    "/{document_id}/index",
    response_model=DocumentIndexResponse,
    status_code=status.HTTP_202_ACCEPTED,
    dependencies=[Requires(Permission.document_write)],
)
async def index_document(
    collection_name: str,
    document_id: UUID,
    session: SessionDep,
    scope: EnvScopeDep,
    force: Annotated[
        bool,
        Query(description="Re-index a document that is already `done`. Costs embedding calls."),
    ] = False,
) -> DocumentIndexResponse:
    document, job = await ingestion_service.enqueue_index(
        session,
        scope,
        collection_name=collection_name,
        document_id=document_id,
        force=force,
    )
    return document_index_response(document, job.id)


@router.get(
    "",
    response_model=DocumentListResponse,
    dependencies=[Requires(Permission.document_read)],
)
async def list_documents(
    collection_name: str,
    session: SessionDep,
    scope: EnvScopeDep,
    limit: Annotated[int, Query(ge=1, le=MAX_PAGE_SIZE)] = DEFAULT_PAGE_SIZE,
    cursor: Annotated[
        UUID | None,
        Query(description="`next_cursor` from the previous page. Omit for the first."),
    ] = None,
) -> DocumentListResponse:
    documents, next_cursor = await documents_service.list_documents(
        session, scope, collection_name=collection_name, limit=limit, cursor=cursor
    )
    return DocumentListResponse(
        documents=[_response(d) for d in documents], next_cursor=next_cursor
    )


@router.get(
    "/{document_id}",
    response_model=DocumentResponse,
    dependencies=[Requires(Permission.document_read)],
)
async def get_document(
    collection_name: str,
    document_id: UUID,
    session: SessionDep,
    scope: EnvScopeDep,
) -> DocumentResponse:
    document = await documents_service.get_document(
        session, scope, collection_name=collection_name, document_id=document_id
    )
    return _response(document)


@router.get(
    "/{document_id}/download",
    response_model=DocumentDownloadResponse,
    dependencies=[Requires(Permission.document_read)],
)
async def download_document(
    collection_name: str,
    document_id: UUID,
    session: SessionDep,
    scope: EnvScopeDep,
) -> DocumentDownloadResponse:
    url, expires_at, filename = await documents_service.download_document(
        session, scope, collection_name=collection_name, document_id=document_id
    )
    return DocumentDownloadResponse(url=url, expires_at=expires_at, filename=filename)


@router.delete(
    "/{document_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Requires(Permission.document_delete)],
)
async def delete_document(
    collection_name: str,
    document_id: UUID,
    session: SessionDep,
    scope: EnvScopeDep,
) -> None:
    await documents_service.delete_document(
        session, scope, collection_name=collection_name, document_id=document_id
    )
