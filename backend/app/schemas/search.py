from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, Field, field_validator

from app.core.exceptions import ValidationFailed

SearchMode = Literal["lexical", "semantic", "hybrid"]

ChunkTypeFilter = Literal["text", "table", "image_caption"]


class SearchRequest(BaseModel):
    query: str = Field(
        min_length=1,
        max_length=1000,
        description="What to look for inside the files. Whitespace-only is rejected.",
    )
    mode: SearchMode = Field(
        default="hybrid",
        description=(
            "How to match: `lexical` (exact keywords, honest `<em>` highlights, facet "
            "counts), `semantic` (dense vectors only — finds paraphrases), or `hybrid` "
            "(both, fused). Defaults to hybrid."
        ),
    )
    top_k: int | None = Field(
        default=None,
        ge=1,
        le=50,
        description=(
            "Maximum DOCUMENTS to return. Defaults to 20. Chunks are matched far more "
            "numerously and grouped under their document before this cap applies."
        ),
    )
    document_id: UUID | None = Field(
        default=None,
        description="Restrict the search to one file in this collection.",
    )
    chunk_type: ChunkTypeFilter | None = Field(
        default=None,
        description="Only chunks of this type: text, table, or image_caption.",
    )
    mime_type: str | None = Field(
        default=None,
        description="Exact media-type filter, e.g. application/pdf.",
    )

    @field_validator("query")
    @classmethod
    def _not_blank(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValidationFailed("query cannot be blank", code="invalid_query")
        return stripped


class DocumentResult(BaseModel):
    document_id: UUID
    filename: str
    mime_type: str = Field(default="application/octet-stream")
    download_url: str = Field(
        description=(
            "Short-lived presigned URL for the source file, attachment disposition. "
            "Expires; fetch and discard."
        ),
    )
    matched_chunks: int = Field(
        description="How many distinct chunks of this document matched the query.",
    )
    pages: list[int] = Field(
        description="Sorted unique page numbers the matching chunks sit on.",
    )
    score: float = Field(
        description="Best constituent chunk score. Comparable within one response only.",
    )
    snippets: list[str] = Field(
        description=(
            "Up to 3 fragments around matches, each at most 320 chars. In lexical mode "
            "matches are wrapped in <em></em>; in semantic/hybrid mode the text is "
            "plain, because a dense match need not contain the query words."
        ),
    )


class SearchResponse(BaseModel):
    query: str
    mode: SearchMode
    total_hits: int = Field(
        description=(
            "Matched CHUNKS: Meilisearch's estimatedTotalHits in lexical mode, the "
            "hydrated chunk count otherwise."
        ),
    )
    total_documents: int = Field(description="len(results).")
    latency_ms: int
    results: list[DocumentResult] = Field(
        description="Documents best-first, at most `top_k` entries.",
    )
    facets: dict[str, Any] | None = Field(
        default=None,
        description=(
            "facetDistribution from Meilisearch in lexical mode; null otherwise, since "
            "neither vector arm can count anything without running every document."
        ),
    )
