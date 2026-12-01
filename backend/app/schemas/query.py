from typing import Self
from uuid import UUID

from pydantic import BaseModel, Field, field_validator, model_validator


class QueryRequest(BaseModel):
    question: str = Field(
        min_length=1,
        max_length=4000,
        description="The question to answer from this collection's documents.",
    )
    top_k: int | None = Field(
        default=None,
        ge=1,
        le=50,
        description="How many chunks to ground the answer in. Defaults to TOP_K_RERANK.",
    )
    generate: bool = Field(
        default=True,
        description=(
            "When false, retrieve and return sources without calling a generation "
            "model. Free and fast — the mode to use while tuning retrieval."
        ),
    )
    document_id: UUID | None = Field(
        default=None,
        description="Restrict retrieval to a single document in this collection.",
    )
    dense_weight: float | None = Field(
        default=None,
        ge=0.0,
        le=10.0,
        description=(
            "How much the vector half of the hybrid search counts, against "
            "`lexical_weight`. Defaults to HYBRID_DENSE_WEIGHT. Only the ratio between "
            "the two matters: 1/2 and 0.5/1 rank identically."
        ),
    )
    lexical_weight: float | None = Field(
        default=None,
        ge=0.0,
        le=10.0,
        description=(
            "How much the keyword half counts. Defaults to HYBRID_LEXICAL_WEIGHT. Raise "
            "it for corpora where the exact word is the answer — API references, code, "
            "contracts with defined terms. Lower it for prose, where a question and the "
            "passage that answers it rarely share vocabulary. 0 removes this half's "
            "influence on the ranking while still reporting the ranks it found."
        ),
    )
    image_weight: float | None = Field(
        default=None,
        ge=0.0,
        le=10.0,
        description=(
            "How much the image arm counts — the search over figure crops embedded as "
            "pictures rather than as the text describing them. Defaults to "
            "HYBRID_IMAGE_WEIGHT. Ignored entirely unless IMAGE_SEARCH_ENABLED is on, "
            "since there is no third arm to weight otherwise. Only figures carry image "
            "vectors, so raising this pushes charts and diagrams up the ranking for "
            "every question, including the ones that wanted prose."
        ),
    )
    use_cache: bool = Field(
        default=True,
        description=(
            "When false, bypass the cached answer and recompute. Set this when comparing "
            "retrieval settings, since a cache hit would hide the change."
        ),
    )
    strict: bool = Field(
        default=True,
        description=(
            "When true (the default), refuse before generation whenever the best "
            "retrieval signal sits below REFUSAL_SCORE_THRESHOLD — the right behavior "
            "for an integration that needs to trust a 'yes' as much as a 'no'. When "
            "false, that pre-generation gate is skipped and the model sees whatever "
            "top_k found regardless of its top score, then decides for itself per its "
            "own instructions to answer only from what it was given. A conversational "
            "surface wants this: the single best-ranked chunk is a poor proxy for "
            "'does anything in top_k answer this', and a broad or oddly-phrased "
            "question can rank the right passage third while still fully supporting "
            "an answer. Retrieval finding literally nothing (`no_sources`) still "
            "refuses either way — there is nothing to hand the model in that case."
        ),
    )

    @field_validator("question")
    @classmethod
    def _not_blank(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("question cannot be blank")
        return stripped

    @model_validator(mode="after")
    def _one_half_must_count(self) -> Self:
        if self.dense_weight == 0.0 and self.lexical_weight == 0.0:
            raise ValueError(
                "dense_weight and lexical_weight cannot both be 0 — at least one half "
                "of the hybrid search has to count for something"
            )
        return self


class CitationResponse(BaseModel):
    position: int = Field(description="The bracketed number used in the answer text.")
    chunk_id: UUID
    document_id: UUID
    filename: str
    page_number: int | None


class SourceResponse(BaseModel):
    position: int
    chunk_id: UUID
    document_id: UUID
    filename: str
    page_number: int | None
    chunk_index: int
    text: str
    score: float = Field(description="Fused RRF score. Comparable within one response only.")
    dense_rank: int | None = Field(
        default=None, description="Rank in the vector search, or null if it was not found there."
    )
    lexical_rank: int | None = Field(
        default=None, description="Rank in the keyword search, or null if not found there."
    )
    image_rank: int | None = Field(
        default=None,
        description=(
            "Rank in the image search — the arm that matched this figure's PIXELS "
            "rather than its description. Null for every source that is not a figure, "
            "and for every source when IMAGE_SEARCH_ENABLED is off. A figure with an "
            "`image_rank` and no `dense_rank` was found by what it looks like and not "
            "by what was written about it, which is the case the arm exists for."
        ),
    )
    cited: bool = Field(description="Whether the answer actually referenced this source.")
    chunk_type: str = Field(
        default="text",
        description=(
            "text | table | image_caption. `image_caption` means this source is a "
            "description of a figure, not prose the author wrote — `text` is what the "
            "vision model saw. Render it as an image, not as a quote."
        ),
    )
    mime_type: str = Field(
        default="",
        description="Media type of the document this chunk came from.",
    )
    image_url: str | None = Field(
        default=None,
        description=(
            "A short-lived signed URL for the picture this source describes — the "
            "stored crop for a figure lifted out of a PDF, or the file itself when the "
            "whole document is an image. Null when no picture was kept: a figure "
            "ingested before crops were stored, or a page transcribed by the OCR rung, "
            "which has no picture regions. Render `text` alongside it, not instead of "
            "it — the description is what was searched. Expires; fetch and discard."
        ),
    )


class QueryResponse(BaseModel):
    question: str
    answer: str | None = Field(
        default=None, description="Null when the request set `generate: false`."
    )
    refused: bool = Field(
        description=(
            "True when the documents did not support an answer. Always false for a "
            "retrieval-only request, which was never asked to answer."
        )
    )
    citations: list[CitationResponse]
    sources: list[SourceResponse] = Field(
        description=(
            "Every chunk that reached the generator, cited or not. The uncited ones are "
            "what distinguish a retrieval failure from a generation failure."
        )
    )
    model: str | None
    latency_ms: int
    cached: bool
    grounding: float | None = Field(
        default=None,
        description=(
            "Best 0..1 relevance signal behind this result (reranker top score, else "
            "top dense cosine). Null when no signal exists, e.g. a collection with no "
            "embeddings yet. REFUSAL_SCORE_THRESHOLD is defined on this scale."
        ),
    )
