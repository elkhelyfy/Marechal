from functools import cached_property
from typing import Self

from pydantic import Field, computed_field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_env: str = "development"

    log_level: str = "info"

    log_format: str = "auto"

    log_access: bool = True
    cors_origins: str = "http://localhost:3000"

    auth_mode: str = "static"
    auth_static_token: str

    jwt_secret: str
    jwt_algorithm: str = "HS256"

    access_token_ttl_minutes: int = Field(default=15, ge=1, le=1440)
    refresh_token_ttl_days: int = Field(default=30, ge=1)
    default_password_length: int = Field(default=16, ge=12, le=64)

    api_key_brand: str = "mar"

    database_url: str

    db_pool_size: int = Field(default=5, ge=1)
    db_max_overflow: int = Field(default=5, ge=0)
    db_pool_recycle_seconds: int = 1800
    db_statement_timeout_ms: int = 30_000
    sql_echo: bool = False

    redis_url: str = "redis://localhost:6379/0"

    metrics_enabled: bool = True
    metrics_worker_port: int = Field(default=9110, ge=0, le=65535)

    s3_endpoint_url: str = "http://localhost:9000"
    s3_public_endpoint_url: str | None = None
    s3_access_key: str = "minioadmin"
    s3_secret_key: str = "minioadmin"
    s3_bucket: str = "marechal-files"
    s3_region: str = "us-east-1"
    s3_presign_ttl_seconds: int = Field(default=300, ge=30, le=86_400)

    max_upload_mb: int = Field(default=100, ge=1, le=2048)

    worker_max_jobs: int = Field(default=4, ge=1, le=64)

    max_batch_files: int = Field(default=20, ge=1, le=200)

    reclaim_grace_hours: int = Field(default=24, ge=0, le=8760)

    meilisearch_url: str = "http://localhost:7700"
    meilisearch_api_key: str = ""
    meili_enabled: bool = True

    qdrant_url: str = "http://localhost:6333"
    qdrant_api_key: str = ""

    ai_provider: str = "openrouter"

    openrouter_api_key: str = ""
    openrouter_base_url: str = "https://openrouter.ai/api/v1"
    openrouter_timeout_seconds: float = Field(default=120.0, gt=0)
    openrouter_referer: str = "http://localhost:8000"
    openrouter_title: str = "Marechal"

    siliconflow_api_key: str = ""
    siliconflow_base_url: str = "https://api.siliconflow.com/v1"
    siliconflow_timeout_seconds: float = Field(default=120.0, gt=0)

    cohere_api_key: str = ""
    cohere_base_url: str = "https://api.cohere.com/v2"
    cohere_timeout_seconds: float = Field(default=120.0, gt=0)

    model_embed: str
    model_rerank: str
    model_generate: str
    model_vision: str
    model_ocr: str = "unused"

    embed_dims: int = Field(default=1024, ge=8, le=8192)
    embed_batch_size: int = Field(default=64, ge=1, le=512)

    image_search_enabled: bool = False
    model_image_embed: str = "embed-v4.0"
    image_embed_dims: int = Field(default=1536, ge=8, le=8192)
    image_embed_batch_size: int = Field(default=8, ge=1, le=96)
    image_embed_cache_ttl_seconds: int = Field(default=2_592_000, ge=0)

    ocr_enabled: bool = True
    image_descriptions_enabled: bool = True

    ocr_max_pages_per_document: int = Field(default=20, ge=0, le=500)

    image_scale: float = Field(default=1.5, ge=0.5, le=4.0)
    docling_page_batch_size: int = Field(default=1, ge=1, le=16)
    docling_queue_max_size: int = Field(default=2, ge=2, le=100)
    vision_max_images_per_document: int = Field(default=40, ge=0, le=1000)
    vision_min_image_pixels: int = Field(default=10_000, ge=0)
    vision_cache_ttl_seconds: int = Field(default=604_800, ge=0)

    chunk_tokens: int = Field(default=450, ge=64, le=4096)
    chunk_overlap_tokens: int = Field(default=60, ge=0)

    contextual_enabled: bool = True
    model_contextual: str = ""
    contextual_max_per_document: int = Field(default=200, ge=0, le=2000)
    contextual_cache_ttl_seconds: int = Field(default=2_592_000, ge=0)

    top_k_retrieve: int = 30
    top_k_rerank: int = 5
    rrf_k: int = 60

    hybrid_dense_weight: float = Field(default=1.0, ge=0.0, le=10.0)
    hybrid_lexical_weight: float = Field(default=1.0, ge=0.0, le=10.0)

    hybrid_image_weight: float = Field(default=1.0, ge=0.0, le=10.0)

    refusal_score_threshold: float = Field(default=0.35, ge=0.0, le=1.0)

    rerank_enabled: bool = True
    rerank_candidates: int = Field(default=20, ge=1, le=100)

    query_cache_ttl_seconds: int = Field(default=300, ge=0)
    embed_cache_ttl_seconds: int = Field(default=604_800, ge=0)

    refusal_text: str = "I don't have enough information in the provided documents to answer that."

    @model_validator(mode="after")
    def _logging_settings_are_usable(self) -> Self:
        levels = {"critical", "error", "warning", "info", "debug"}
        if self.log_level.strip().casefold() not in levels:
            raise ValueError(
                f"log_level is {self.log_level!r}; expected one of {', '.join(sorted(levels))}"
            )
        if self.log_format.strip().casefold() not in {"text", "json", "auto"}:
            raise ValueError(f"log_format is {self.log_format!r}; expected text, json or auto")
        return self

    @model_validator(mode="after")
    def _overlap_fits_in_window(self) -> Self:
        if self.chunk_overlap_tokens >= self.chunk_tokens:
            raise ValueError(
                f"chunk_overlap_tokens ({self.chunk_overlap_tokens}) must be smaller than "
                f"chunk_tokens ({self.chunk_tokens})"
            )
        return self

    @model_validator(mode="after")
    def _hybrid_weights_are_not_both_zero(self) -> Self:
        if self.hybrid_dense_weight == 0.0 and self.hybrid_lexical_weight == 0.0:
            raise ValueError(
                "hybrid_dense_weight and hybrid_lexical_weight cannot both be 0 — "
                "every candidate would score zero and the ranking would collapse to "
                "the tie-break. To disable one half, set the other above 0."
            )
        return self

    @model_validator(mode="after")
    def _image_search_has_a_key(self) -> Self:
        if not self.image_search_enabled:
            return self

        if not self.cohere_api_key:
            raise ValueError(
                "image_search_enabled is true but COHERE_API_KEY is unset. The image "
                "arm has no other provider to fall back to — no OpenAI-compatible "
                "backend in this project serves a multimodal embedding model. Set the "
                "key, or set IMAGE_SEARCH_ENABLED=false."
            )

        if self.model_image_embed.strip().casefold() in {"", "unused", "none", "disabled"}:
            raise ValueError(
                f"image_search_enabled is true but model_image_embed is "
                f"{self.model_image_embed!r}. Set MODEL_IMAGE_EMBED to a multimodal "
                "embedding model (embed-v4.0), or set IMAGE_SEARCH_ENABLED=false."
            )
        return self

    @model_validator(mode="after")
    def _rerank_has_a_model(self) -> Self:
        if not self.rerank_enabled:
            return self

        if self.model_rerank.strip().casefold() in {"", "unused", "none", "disabled"}:
            raise ValueError(
                f"rerank_enabled is true but model_rerank is {self.model_rerank!r}. "
                "Set MODEL_RERANK to a reranking model served by OpenRouter's "
                "POST /rerank (cohere/rerank-v3.5, qwen/qwen3-reranker-8b), or set "
                "RERANK_ENABLED=false."
            )

        if self.rerank_candidates <= self.top_k_rerank:
            raise ValueError(
                f"rerank_candidates ({self.rerank_candidates}) must be greater than "
                f"top_k_rerank ({self.top_k_rerank}), or reranking cannot change what "
                "reaches the generator"
            )
        return self

    @model_validator(mode="after")
    def _vision_has_a_model(self) -> Self:
        if not self.image_descriptions_enabled:
            return self

        if self.model_vision.strip().casefold() in {"", "unused", "none", "disabled"}:
            raise ValueError(
                f"image_descriptions_enabled is true but model_vision is "
                f"{self.model_vision!r}. Set MODEL_VISION to a vision-capable chat model "
                "on OpenRouter (see env.example for verified options), or set "
                "IMAGE_DESCRIPTIONS_ENABLED=false to go back to discarding images."
            )
        return self

    @computed_field
    @cached_property
    def cors_origins_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def max_upload_bytes(self) -> int:
        return self.max_upload_mb * 1024 * 1024

    @property
    def is_production(self) -> bool:
        return self.app_env == "production"


settings = Settings()
