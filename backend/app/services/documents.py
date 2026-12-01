import asyncio
import hashlib
import posixpath
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, BinaryIO, Final
from uuid import UUID

from anyio import to_thread
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.clients import s3
from app.core.config import settings
from app.core.exceptions import (
    NotFound,
    PayloadTooLarge,
    UnsupportedMediaType,
    ValidationFailed,
)
from app.core.scope import Scope
from app.db.enums import DocumentSource, ProcessingType
from app.db.model.document import Document
from app.services import collections as collections_service

SUPPORTED_MEDIA_TYPES: Final[dict[str, str]] = {
    ".pdf": "application/pdf",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    ".csv": "text/csv",
    ".txt": "text/plain",
    ".md": "text/markdown",
    ".html": "text/html",
    ".htm": "text/html",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".gif": "image/gif",
}

DEFAULT_PAGE_SIZE: Final[int] = 50
MAX_PAGE_SIZE: Final[int] = 200

_HASH_CHUNK: Final[int] = 1 << 20


def _safe_filename(raw: str) -> str:
    name = raw.replace("\\", "/").rsplit("/", 1)[-1].strip()
    name = "".join(c for c in name if c.isprintable())
    if not name or name in {".", ".."}:
        raise ValidationFailed("the upload has no usable filename", code="invalid_filename")
    return name[:255]


def _resolve_media_type(filename: str) -> str:
    ext = posixpath.splitext(filename)[1].lower()
    media_type = SUPPORTED_MEDIA_TYPES.get(ext)
    if media_type is None:
        supported = ", ".join(sorted(SUPPORTED_MEDIA_TYPES))
        raise UnsupportedMediaType(
            f"'{ext or filename}' cannot be parsed; supported types are: {supported}"
        )
    return media_type


def _digest_and_size(stream: BinaryIO, limit: int) -> tuple[str, int]:
    try:
        stream.seek(0, 2)
        size = stream.tell()
        stream.seek(0)
    except OSError, AttributeError:
        return _digest_and_size_streaming(stream, limit)

    if size > limit:
        raise PayloadTooLarge(f"file exceeds the {settings.max_upload_mb} MB upload limit")

    digest = hashlib.file_digest(stream, "sha256").hexdigest()
    stream.seek(0)
    return digest, size


def _digest_and_size_streaming(stream: BinaryIO, limit: int) -> tuple[str, int]:
    hasher = hashlib.sha256()
    size = 0
    while chunk := stream.read(_HASH_CHUNK):
        size += len(chunk)
        if size > limit:
            raise PayloadTooLarge(f"file exceeds the {settings.max_upload_mb} MB upload limit")
        hasher.update(chunk)

    try:
        stream.seek(0)
    except (OSError, AttributeError) as exc:
        raise ValidationFailed(
            "the upload stream cannot be rewound and so cannot be stored",
            code="unseekable_upload",
        ) from exc
    return hasher.hexdigest(), size


def _storage_key(org_id: UUID, content_hash: str, filename: str) -> str:
    ext = posixpath.splitext(filename)[1].lower()
    return f"org/{org_id}/{content_hash[:2]}/{content_hash[2:4]}/{content_hash}{ext}"


async def upload_document(
    session: AsyncSession,
    scope: Scope,
    *,
    collection_name: str,
    stream: BinaryIO,
    filename: str,
    processing_type: ProcessingType,
    custom_metadata: dict[str, Any] | None = None,
) -> tuple[Document, bool]:
    filename = _safe_filename(filename)
    media_type = _resolve_media_type(filename)
    collection_id = await collections_service.resolve_collection_id(
        session, scope, name=collection_name
    )

    content_hash, size_bytes = await to_thread.run_sync(
        _digest_and_size, stream, settings.max_upload_bytes
    )

    existing = await _find_by_hash(session, scope, collection_id, content_hash)
    if existing is not None:
        return existing, False

    storage_key = _storage_key(scope.org_id, content_hash, filename)
    await s3.put_stream(storage_key, stream, content_type=media_type)

    document = Document(
        org_id=scope.org_id,
        env_id=scope.env_id,
        collection_id=collection_id,
        filename=filename,
        mime_type=media_type,
        size_bytes=size_bytes,
        storage_key=storage_key,
        content_hash=content_hash,
        source=DocumentSource.upload,
        processing_type=processing_type,
        custom_metadata=custom_metadata or {},
    )

    try:
        async with session.begin_nested():
            session.add(document)
            await session.flush()
    except IntegrityError:
        session.expunge(document)
        winner = await _find_by_hash(session, scope, collection_id, content_hash)
        if winner is None:
            raise
        return winner, False

    return document, True


@dataclass(frozen=True, slots=True)
class _PreparedFile:
    filename: str
    media_type: str
    content_hash: str
    size_bytes: int
    storage_key: str


@dataclass(frozen=True, slots=True)
class BatchFileOutcome:
    filename: str
    document: Document | None = None
    error: str | None = None
    created: bool = False


async def upload_documents_batch(
    session: AsyncSession,
    scope: Scope,
    *,
    collection_name: str,
    files: Sequence[tuple[str, BinaryIO]],
    processing_type: ProcessingType,
    custom_metadata: dict[str, Any] | None = None,
) -> list[BatchFileOutcome]:
    collection_id = await collections_service.resolve_collection_id(
        session, scope, name=collection_name
    )

    prepared: list[BatchFileOutcome | _PreparedFile] = []

    async def _prepare(filename_raw: str, stream: BinaryIO) -> BatchFileOutcome | _PreparedFile:
        filename = filename_raw
        try:
            filename = _safe_filename(filename)
            media_type = _resolve_media_type(filename)
        except (ValidationFailed, UnsupportedMediaType) as exc:
            return BatchFileOutcome(filename=filename_raw, error=exc.message)
        try:
            content_hash, size_bytes = await to_thread.run_sync(
                _digest_and_size, stream, settings.max_upload_bytes
            )
        except PayloadTooLarge as exc:
            return BatchFileOutcome(filename=filename, error=exc.message)
        try:
            storage_key = _storage_key(scope.org_id, content_hash, filename)
            await s3.put_stream(storage_key, stream, content_type=media_type)
        except Exception as exc:
            return BatchFileOutcome(
                filename=filename, error=f"storage rejected the file ({type(exc).__name__})"
            )
        return _PreparedFile(
            filename=filename,
            media_type=media_type,
            content_hash=content_hash,
            size_bytes=size_bytes,
            storage_key=storage_key,
        )

    prepared.extend(await asyncio.gather(*(_prepare(name, stream) for name, stream in files)))

    seen_in_batch: dict[str, Document] = {}
    outcomes: list[BatchFileOutcome] = []
    for entry in prepared:
        if isinstance(entry, BatchFileOutcome):
            outcomes.append(entry)
            continue

        document = seen_in_batch.get(entry.content_hash)
        if document is None:
            document = await _find_by_hash(session, scope, collection_id, entry.content_hash)
        if document is not None:
            outcomes.append(BatchFileOutcome(filename=entry.filename, document=document))
            continue

        document = Document(
            org_id=scope.org_id,
            env_id=scope.env_id,
            collection_id=collection_id,
            filename=entry.filename,
            mime_type=entry.media_type,
            size_bytes=entry.size_bytes,
            storage_key=entry.storage_key,
            content_hash=entry.content_hash,
            source=DocumentSource.upload,
            processing_type=processing_type,
            custom_metadata=custom_metadata or {},
        )
        created = True
        try:
            async with session.begin_nested():
                session.add(document)
                await session.flush()
        except IntegrityError:
            session.expunge(document)
            winner = await _find_by_hash(session, scope, collection_id, entry.content_hash)
            if winner is None:
                raise
            document = winner
            created = False
        seen_in_batch[entry.content_hash] = document
        outcomes.append(
            BatchFileOutcome(filename=entry.filename, document=document, created=created)
        )

    return outcomes


async def list_documents(
    session: AsyncSession,
    scope: Scope,
    *,
    collection_name: str,
    limit: int = DEFAULT_PAGE_SIZE,
    cursor: UUID | None = None,
) -> tuple[list[Document], UUID | None]:
    limit = max(1, min(limit, MAX_PAGE_SIZE))
    collection_id = await collections_service.resolve_collection_id(
        session, scope, name=collection_name
    )

    statement = (
        select(Document)
        .where(
            Document.env_id == scope.env_id,
            Document.collection_id == collection_id,
            Document.deleted_at.is_(None),
        )
        .order_by(Document.id.desc())
        .limit(limit + 1)
    )
    if cursor is not None:
        statement = statement.where(Document.id < cursor)

    rows = list((await session.scalars(statement)).all())
    if len(rows) > limit:
        return rows[:limit], rows[limit - 1].id
    return rows, None


async def get_document(
    session: AsyncSession, scope: Scope, *, collection_name: str, document_id: UUID
) -> Document:
    return await _load(session, scope, collection_name=collection_name, document_id=document_id)


async def download_document(
    session: AsyncSession, scope: Scope, *, collection_name: str, document_id: UUID
) -> tuple[str, datetime, str]:
    document = await _load(session, scope, collection_name=collection_name, document_id=document_id)
    url = s3.presigned_get_url(document.storage_key, filename=document.filename)
    expires_at = datetime.now(UTC) + timedelta(seconds=settings.s3_presign_ttl_seconds)
    return url, expires_at, document.filename


async def delete_document(
    session: AsyncSession, scope: Scope, *, collection_name: str, document_id: UUID
) -> None:
    document = await _load(session, scope, collection_name=collection_name, document_id=document_id)
    document.deleted_at = datetime.now(UTC)


async def _find_by_hash(
    session: AsyncSession, scope: Scope, collection_id: UUID, content_hash: str
) -> Document | None:
    return await session.scalar(
        select(Document).where(
            Document.env_id == scope.env_id,
            Document.collection_id == collection_id,
            Document.content_hash == content_hash,
            Document.deleted_at.is_(None),
        )
    )


async def _load(
    session: AsyncSession, scope: Scope, *, collection_name: str, document_id: UUID
) -> Document:
    collection_id = await collections_service.resolve_collection_id(
        session, scope, name=collection_name
    )
    document = await session.scalar(
        select(Document).where(
            Document.env_id == scope.env_id,
            Document.collection_id == collection_id,
            Document.id == document_id,
            Document.deleted_at.is_(None),
        )
    )
    if document is None:
        raise NotFound(f"no document '{document_id}' in collection '{collection_name}'")
    return document
