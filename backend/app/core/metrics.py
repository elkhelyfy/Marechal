from __future__ import annotations

import os
import time
from collections.abc import Iterator
from contextlib import contextmanager

from prometheus_client import CollectorRegistry, Counter, Gauge, Histogram, multiprocess

MULTIPROCESS = bool(os.environ.get("PROMETHEUS_MULTIPROC_DIR"))


def build_registry() -> CollectorRegistry:
    if not MULTIPROCESS:
        from prometheus_client import REGISTRY

        return REGISTRY

    registry = CollectorRegistry()
    multiprocess.MultiProcessCollector(registry)
    return registry


_LLM_BUCKETS = (0.1, 0.25, 0.5, 1, 2, 3, 5, 8, 13, 21, 34, 60, 120)

_QUERY_BUCKETS = (0.01, 0.05, 0.1, 0.25, 0.5, 1, 2, 3, 5, 8, 13, 21, 34, 60, 120)

_STAGE_BUCKETS = (0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2, 5, 10)

_INGEST_BUCKETS = (1, 5, 15, 30, 60, 120, 300, 600, 1200, 1800)

_SCORE_BUCKETS = (0.0, 0.1, 0.2, 0.3, 0.35, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0)

_COUNT_BUCKETS = (0, 1, 2, 3, 5, 8, 10, 15, 20, 30, 50, 100)


build_info = Gauge(
    "marechal_build_info",
    "Build and configuration identity. Always 1; read the labels.",
    ["version", "app_env", "component", "model_embed", "model_generate", "rerank_enabled"],
    multiprocess_mode="max" if MULTIPROCESS else "all",
)


query_total = Counter(
    "marechal_query_total",
    "Queries served, by what the query did.",
    ["generated", "refused", "cached"],
)

query_duration = Histogram(
    "marechal_query_duration_seconds",
    "End-to-end query latency, from service entry to assembled result.",
    ["generated", "cached"],
    buckets=_QUERY_BUCKETS,
)

query_top_score = Histogram(
    "marechal_query_top_score",
    "Best grounding signal of the query: the reranker's top relevance score when it "
    "ran, else the top raw dense cosine. Comparable to REFUSAL_SCORE_THRESHOLD.",
    buckets=_SCORE_BUCKETS,
)

query_refusals_total = Counter(
    "marechal_query_refusals_total",
    "Refusals by cause: no_sources (retrieval empty) or low_grounding "
    "(hits existed but the best relevance signal sat below the threshold).",
    ["reason"],
)

query_results_returned = Histogram(
    "marechal_query_results_returned",
    "Chunks returned to the caller after reranking.",
    buckets=_COUNT_BUCKETS,
)

query_cache_total = Counter(
    "marechal_query_cache_total",
    "Answer-cache outcomes.",
    ["result"],
)

query_failures_total = Counter(
    "marechal_query_failures_total",
    "Queries that raised before returning a result.",
    ["error"],
)


retrieval_stage_duration = Histogram(
    "marechal_retrieval_stage_duration_seconds",
    "Time in each retrieval stage.",
    ["stage"],
    buckets=_STAGE_BUCKETS,
)

retrieval_hits = Histogram(
    "marechal_retrieval_hits",
    "Candidate counts at each point in the funnel.",
    ["stage"],
    buckets=_COUNT_BUCKETS,
)

retrieval_half_failures_total = Counter(
    "marechal_retrieval_half_failures_total",
    "A half of hybrid retrieval failed and was degraded to empty. Non-zero means "
    "answers are being generated from part of the index, with no error to the caller.",
    ["half"],
)

retrieval_empty_total = Counter(
    "marechal_retrieval_empty_total",
    "Retrievals where both halves returned nothing.",
)

rerank_displaced = Histogram(
    "marechal_rerank_displaced",
    "Positions the reranker moved. Flat zero means reranking is being paid for and "
    "changing nothing.",
    buckets=_COUNT_BUCKETS,
)


llm_requests_total = Counter(
    "marechal_llm_requests_total",
    "Attempts against a model provider. One per HTTP call, so retries count.",
    ["provider", "path", "outcome"],
)

llm_duration = Histogram(
    "marechal_llm_duration_seconds",
    "Model provider round trip, per attempt.",
    ["provider", "path"],
    buckets=_LLM_BUCKETS,
)

llm_retries_total = Counter(
    "marechal_llm_retries_total",
    "Retries the tenacity policy performed, counted as it sleeps.",
    ["provider", "path"],
)

llm_tokens_total = Counter(
    "marechal_llm_tokens_total",
    "Tokens reported by the provider. The billing signal.",
    ["model", "kind"],
)


embed_texts_total = Counter(
    "marechal_embed_texts_total",
    "Texts embedded, by whether the Redis cache served them.",
    ["result"],
)

image_embed_total = Counter(
    "marechal_image_embed_total",
    "Figure crops sent to the multimodal embedding model. `failed`, `unreadable` and "
    "`oversize` are all non-fatal — each one is a figure retrievable by its "
    "description but not by its pixels, which is invisible in every other series.",
    ["result"],
)


ingest_documents_total = Counter(
    "marechal_ingest_documents_total",
    "Documents that reached a terminal ingest state.",
    ["outcome"],
)

ingest_duration = Histogram(
    "marechal_ingest_duration_seconds",
    "Wall clock for one document, storage fetch to Meilisearch write.",
    buckets=_INGEST_BUCKETS,
)

ingest_stage_duration = Histogram(
    "marechal_ingest_stage_duration_seconds",
    "Time in each ingest stage.",
    ["stage"],
    buckets=_INGEST_BUCKETS,
)

contextual_chunks_total = Counter(
    "marechal_contextual_chunks_total",
    "Contextual-chunking outcomes per chunk. enriched = model wrote the header; "
    "cap = document's enrichment budget spent, heading path kept; failed = model "
    "call returned nothing usable, heading path kept.",
    ["result"],
)

ingest_chunks = Histogram(
    "marechal_ingest_chunks",
    "Chunks produced per document.",
    buckets=(1, 5, 10, 25, 50, 100, 250, 500, 1000, 2500),
)

ingest_pages = Histogram(
    "marechal_ingest_pages",
    "Pages parsed per document.",
    buckets=(1, 2, 5, 10, 25, 50, 100, 250, 500),
)

ingest_in_progress = Gauge(
    "marechal_ingest_in_progress",
    "Documents being indexed right now. Capped by WorkerSettings.max_jobs.",
    multiprocess_mode="livesum" if MULTIPROCESS else "all",
)


@contextmanager
def observe(histogram: Histogram, **labels: str) -> Iterator[None]:
    started = time.perf_counter()
    try:
        yield
    finally:
        target = histogram.labels(**labels) if labels else histogram
        target.observe(time.perf_counter() - started)


def flag(value: bool) -> str:
    return "true" if value else "false"


def record_build_info(component: str) -> None:
    from app.core.config import settings

    build_info.labels(
        version="0.1.0",
        app_env=settings.app_env,
        component=component,
        model_embed=settings.model_embed,
        model_generate=settings.model_generate,
        rerank_enabled=flag(settings.rerank_enabled),
    ).set(1)
