import logging
import re
import time
from collections import defaultdict
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai import image_embed
from app.clients import meili, s3
from app.core.config import settings
from app.core.exceptions import ValidationFailed
from app.core.scope import Scope
from app.db.model.document import Document
from app.retrieval.search import retrieve
from app.schemas.search import DocumentResult, SearchMode, SearchResponse
from app.services import collections as collections_service
from app.services import spaces as spaces_service

logger = logging.getLogger(__name__)

DEFAULT_TOP_K = 20

_SNIPPET_CHARS = 320
_SNIPPETS_PER_DOCUMENT = 3
_EM = "<em>"
_EM_CLOSE = "</em>"
_SNIPPET_CONTEXT = _SNIPPET_CHARS // 2
_DANGLING_TAG_TAIL = re.compile(r"<[^>]*$")


@dataclass(frozen=True, slots=True)
class _Hit:
    document_id: UUID
    page_number: int | None
    score: float
    snippet: str


@dataclass(frozen=True, slots=True)
class _DocMeta:
    filename: str
    mime_type: str | None
    storage_key: str


@dataclass(frozen=True, slots=True)
class _Group:
    document_id: UUID
    pages: list[int]
    matched_chunks: int
    score: float
    snippets: list[str]


async def search(
    session: AsyncSession,
    scope: Scope,
    *,
    collection_name: str,
    query: str,
    mode: SearchMode = "hybrid",
    top_k: int | None = None,
    document_id: UUID | None = None,
    chunk_type: str | None = None,
    mime_type: str | None = None,
) -> SearchResponse:
    started = time.perf_counter()
    stripped = (query or "").strip()
    if not stripped:
        raise ValidationFailed("query cannot be blank", code="invalid_query")

    collection_id = await collections_service.resolve_collection_id(
        session, scope, name=collection_name
    )
    keep = top_k if top_k is not None else DEFAULT_TOP_K
    fetch = min(200, keep * 8)

    if mode == "lexical":
        hits, total_hits, doc_meta, facets = await _lexical(
            session,
            scope.env_id,
            collection_id=collection_id,
            query=stripped,
            fetch=fetch,
            document_id=document_id,
            chunk_type=chunk_type,
            mime_type=mime_type,
        )
    else:
        hits, total_hits, doc_meta, facets = await _vector(
            session,
            scope,
            collection_id=collection_id,
            query=stripped,
            keep=keep,
            fetch=fetch,
            document_id=document_id,
            semantic=mode == "semantic",
        )

    results: list[DocumentResult] = []
    vanished: list[str] = []
    for group in _group(hits, keep=keep):
        meta = doc_meta.get(group.document_id)
        if meta is None:
            vanished.append(str(group.document_id))
            continue
        results.append(
            DocumentResult(
                document_id=group.document_id,
                filename=meta.filename,
                mime_type=meta.mime_type or "application/octet-stream",
                download_url=s3.presigned_get_url(meta.storage_key, filename=meta.filename),
                matched_chunks=group.matched_chunks,
                pages=group.pages,
                score=group.score,
                snippets=group.snippets,
            )
        )
    if vanished:
        logger.info(
            "search_documents_vanished",
            extra={"collection_id": str(collection_id), "dropped": vanished},
        )

    return SearchResponse(
        query=stripped,
        mode=mode,
        total_hits=total_hits,
        total_documents=len(results),
        latency_ms=int((time.perf_counter() - started) * 1000),
        results=results,
        facets=facets,
    )


async def _lexical(
    session: AsyncSession,
    env_id: UUID,
    *,
    collection_id: UUID,
    query: str,
    fetch: int,
    document_id: UUID | None,
    chunk_type: str | None,
    mime_type: str | None,
) -> tuple[list[_Hit], int, dict[UUID, _DocMeta], dict[str, Any]]:
    await meili.ensure_index(collection_id)
    result = await meili.search_documents(
        collection_id,
        query=query,
        limit=fetch,
        document_id=document_id,
        chunk_type=chunk_type,
        mime_type=mime_type,
        facets=True,
    )
    raw_hits: list[dict[str, Any]] = result.get("hits", [])
    total = int(result.get("estimatedTotalHits") or len(raw_hits))

    hits: list[_Hit] = []
    ids: set[UUID] = set()
    for hit in raw_hits:
        document_id_hit = _hit_document_id(hit)
        if document_id_hit is None:
            continue
        ids.add(document_id_hit)
        hits.append(
            _Hit(
                document_id=document_id_hit,
                page_number=_hit_page(hit),
                score=float(hit.get("_rankingScore") or 0.0),
                snippet=_highlight_snippet(hit),
            )
        )

    doc_meta: dict[UUID, _DocMeta] = {}
    if ids:
        rows = (
            await session.execute(
                select(
                    Document.id, Document.filename, Document.mime_type, Document.storage_key
                ).where(
                    Document.id.in_(ids),
                    Document.env_id == env_id,
                    Document.deleted_at.is_(None),
                )
            )
        ).all()
        doc_meta = {
            row.id: _DocMeta(
                filename=row.filename, mime_type=row.mime_type, storage_key=row.storage_key
            )
            for row in rows
        }
    return hits, total, doc_meta, dict(result.get("facetDistribution") or {})


async def _vector(
    session: AsyncSession,
    scope: Scope,
    *,
    collection_id: UUID,
    query: str,
    keep: int,
    fetch: int,
    document_id: UUID | None,
    semantic: bool,
) -> tuple[list[_Hit], int, dict[UUID, _DocMeta], None]:
    space = await spaces_service.active_space(
        session, env_id=scope.env_id, collection_id=collection_id
    )

    dense_weight = 1.0 if semantic else None
    lexical_weight = 0.0 if semantic else None
    image_weight = settings.hybrid_image_weight if semantic and image_embed.enabled() else None

    outcome = await retrieve(
        session,
        env_id=scope.env_id,
        collection_id=collection_id,
        space_id=space.id if space is not None else None,
        question=query,
        top_k=min(100, keep * 4),
        candidates=fetch,
        document_id=document_id,
        dense_weight=dense_weight,
        lexical_weight=lexical_weight,
        image_weight=image_weight,
    )

    doc_meta: dict[UUID, _DocMeta] = {}
    hits: list[_Hit] = []
    for item in outcome.hits:
        if item.document_id not in doc_meta:
            doc_meta[item.document_id] = _DocMeta(
                filename=item.filename, mime_type=item.mime_type, storage_key=item.storage_key
            )
        hits.append(
            _Hit(
                document_id=item.document_id,
                page_number=item.page_number,
                score=item.score,
                snippet=item.text[:_SNIPPET_CHARS],
            )
        )
    return hits, len(outcome.hits), doc_meta, None


def _group(hits: list[_Hit], *, keep: int) -> list[_Group]:
    by_doc: dict[UUID, list[_Hit]] = defaultdict(list)
    for hit in hits:
        by_doc[hit.document_id].append(hit)

    groups: list[_Group] = []
    for document_id, doc_hits in by_doc.items():
        pages = sorted({hit.page_number for hit in doc_hits if hit.page_number is not None})
        groups.append(
            _Group(
                document_id=document_id,
                pages=pages,
                matched_chunks=len(doc_hits),
                score=max(hit.score for hit in doc_hits),
                snippets=_snippets(doc_hits),
            )
        )

    groups.sort(key=lambda group: group.score, reverse=True)
    return groups[:keep]


def _snippets(doc_hits: list[_Hit]) -> list[str]:
    chosen: list[str] = []
    seen_pages: set[int] = set()

    deferred: list[_Hit] = []
    for hit in doc_hits:
        if len(chosen) >= _SNIPPETS_PER_DOCUMENT:
            break
        if hit.page_number is None:
            deferred.append(hit)
        elif hit.page_number not in seen_pages:
            seen_pages.add(hit.page_number)
            chosen.append(hit.snippet)

    for hit in deferred + [hit for hit in doc_hits if hit.page_number in seen_pages]:
        if len(chosen) >= _SNIPPETS_PER_DOCUMENT:
            break
        if hit.snippet not in chosen:
            chosen.append(hit.snippet)
    return chosen


def _highlight_snippet(hit: dict[str, Any]) -> str:
    formatted = hit.get("_formatted")
    text = formatted.get("text") if isinstance(formatted, dict) else None
    if not text:
        text = hit.get("text") or ""
    return _window(text)


def _window(text: str) -> str:
    flat = " ".join(text.split())
    pos = flat.find(_EM)
    if pos == -1:
        return flat[:_SNIPPET_CHARS]

    start = max(0, pos - _SNIPPET_CONTEXT)
    end = min(len(flat), start + _SNIPPET_CHARS)

    if start > 0:
        space = flat.find(" ", start, pos)
        if space != -1:
            start = space + 1
    if end < len(flat):
        space = flat.rfind(" ", pos + len(_EM), end)
        if space != -1:
            end = space

    snippet = flat[start:end].strip()
    return _DANGLING_TAG_TAIL.sub("", snippet)


def _hit_document_id(hit: dict[str, Any]) -> UUID | None:
    raw = hit.get("document_id")
    try:
        return UUID(str(raw))
    except ValueError:
        logger.warning("meili_search_hit_bad_document_id", extra={"id": str(hit.get("id"))})
        return None


def _hit_page(hit: dict[str, Any]) -> int | None:
    value = hit.get("page_number")
    return value if isinstance(value, int) and not isinstance(value, bool) else None
