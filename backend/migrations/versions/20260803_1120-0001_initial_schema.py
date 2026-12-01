from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


RLS_TABLES = (
    "collections",
    "documents",
    "chunks",
    "chunk_relations",
    "embedding_spaces",
    "jobs",
    "job_items",
    "parsers",
    "eval_suites",
    "eval_questions",
    "eval_runs",
    "query_logs",
)

PGVECTOR_TABLES = ("chunk_embeddings",)

ENUM_TYPES = (
    "environment_kind",
    "processing_type",
    "document_source",
    "document_status",
    "chunk_type",
    "job_kind",
    "job_status",
    "job_item_status",
    "space_status",
    "membership_role",
)

ALL_TABLES = (
    "chunk_relations",
    "job_items",
    "eval_runs",
    "eval_questions",
    "chunks",
    "query_logs",
    "jobs",
    "idempotency_keys",
    "eval_suites",
    "embedding_spaces",
    "documents",
    "collections",
    "api_keys",
    "org_memberships",
    "environments",
    "users",
    "parsers",
    "organizations",
)

PGVECTOR_ALL_TABLES = ("chunk_embeddings",)

DROPPED_TABLES: tuple[str, ...] = ()

ENUMS = (
    "CREATE TYPE environment_kind AS ENUM ('development', 'staging', 'production')",
    "CREATE TYPE processing_type  AS ENUM ('basic', 'advanced')",
    "CREATE TYPE document_source  AS ENUM ('upload', 's3', 'gcs', 'azure', 'url')",
    """CREATE TYPE document_status AS ENUM ('pending', 'queued', 'parsing', 'chunking',
                                           'embedding', 'indexing', 'done', 'failed')""",
    "CREATE TYPE chunk_type AS ENUM ('text', 'table', 'image_caption', 'visual')",
    """CREATE TYPE job_kind AS ENUM ('index_upload', 'index_s3', 'index_gcs',
                                    'index_azure', 'reembed_space', 'promote')""",
    """CREATE TYPE job_status AS ENUM ('queued', 'running', 'completed',
                                      'completed_with_failures', 'failed', 'cancelled')""",
    "CREATE TYPE job_item_status AS ENUM ('pending', 'running', 'done', 'failed')",
    "CREATE TYPE space_status    AS ENUM ('building', 'active', 'retired')",
    "CREATE TYPE membership_role AS ENUM ('owner', 'admin', 'member')",
)

MANAGEMENT_PLANE = (
    """
    CREATE TABLE organizations (
        id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        name         text NOT NULL,
        created_at   timestamptz NOT NULL DEFAULT now()
    )
    """,
    """
    CREATE TABLE environments (
        id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        org_id       uuid NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
        kind         environment_kind NOT NULL,
        created_at   timestamptz NOT NULL DEFAULT now(),
        UNIQUE (org_id, kind)                       -- one dev, one staging, one prod
    )
    """,
    """
    CREATE TABLE users (
        id             uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        email          text NOT NULL UNIQUE,
        password_hash  text,                        -- null if external auth provider
        created_at     timestamptz NOT NULL DEFAULT now()
    )
    """,
    """
    CREATE TABLE org_memberships (
        user_id      uuid NOT NULL REFERENCES users(id)         ON DELETE CASCADE,
        org_id       uuid NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
        role         membership_role NOT NULL DEFAULT 'member',
        created_at   timestamptz NOT NULL DEFAULT now(),
        PRIMARY KEY (user_id, org_id)
    )
    """,
    """
    CREATE TABLE api_keys (
        id             uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        org_id         uuid NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
        env_id         uuid NOT NULL REFERENCES environments(id)  ON DELETE CASCADE,
        name           text NOT NULL DEFAULT 'default',
        key_prefix     text NOT NULL,
        key_hash       text NOT NULL UNIQUE,        -- sha256 hex of the full secret
        permissions    text[] NOT NULL DEFAULT '{query,index}',
        request_count  bigint NOT NULL DEFAULT 0,   -- operational now, metering later
        last_used_at   timestamptz,
        revoked_at     timestamptz,                 -- soft revoke; never delete (audit)
        created_at     timestamptz NOT NULL DEFAULT now()
    )
    """,
    "CREATE INDEX api_keys_prefix_idx ON api_keys (key_prefix) WHERE revoked_at IS NULL",
)

DATA_PLANE = (
    """
    CREATE TABLE collections (
        id               uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        org_id           uuid NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
        env_id           uuid NOT NULL REFERENCES environments(id)  ON DELETE CASCADE,
        name             text NOT NULL CHECK (name ~ '^[a-z0-9][a-z0-9_-]{0,62}$'),
        title            text,                      -- editable human label
        description      text,
        active_space_id  uuid,                      -- FK added after embedding_spaces
        parser_id        uuid,                      -- FK added after parsers
        created_at       timestamptz NOT NULL DEFAULT now(),
        deleted_at       timestamptz                -- soft delete
    )
    """,
    """
    CREATE UNIQUE INDEX collections_env_name_uq
        ON collections (env_id, name) WHERE deleted_at IS NULL
    """,
    "CREATE INDEX collections_org_idx ON collections (org_id)",
    """
    CREATE FUNCTION forbid_collection_rename() RETURNS trigger AS $$
    BEGIN
        IF NEW.name IS DISTINCT FROM OLD.name THEN
            RAISE EXCEPTION 'collection name is immutable';
        END IF;
        RETURN NEW;
    END $$ LANGUAGE plpgsql
    """,
    """
    CREATE TRIGGER collections_name_immutable
        BEFORE UPDATE ON collections
        FOR EACH ROW EXECUTE FUNCTION forbid_collection_rename()
    """,
    """
    CREATE TABLE documents (
        id               uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        org_id           uuid NOT NULL,
        env_id           uuid NOT NULL,
        collection_id    uuid NOT NULL REFERENCES collections(id) ON DELETE CASCADE,
        filename         text NOT NULL,
        mime_type        text NOT NULL,
        size_bytes       bigint,
        storage_key      text NOT NULL,             -- object path: org/env/collection/doc
        content_hash     text NOT NULL,             -- ingestion idempotency anchor
        source           document_source NOT NULL,
        processing_type  processing_type NOT NULL,  -- REQUIRED, no default: cost decision
        status           document_status NOT NULL DEFAULT 'pending',
        error_reason     text,
        page_count       int,
        custom_metadata  jsonb NOT NULL DEFAULT '{}',
        created_at       timestamptz NOT NULL DEFAULT now(),
        indexed_at       timestamptz,
        deleted_at       timestamptz
    )
    """,
    """
    CREATE UNIQUE INDEX documents_dedupe_uq
        ON documents (collection_id, content_hash) WHERE deleted_at IS NULL
    """,
    "CREATE INDEX documents_env_coll_idx ON documents (env_id, collection_id)",
    """
    CREATE INDEX documents_status_idx ON documents (status)
        WHERE status NOT IN ('done', 'failed')
    """,
    """
    CREATE TABLE chunks (
        id                uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        org_id            uuid NOT NULL,
        env_id            uuid NOT NULL,             -- THE isolation column
        collection_id     uuid NOT NULL,
        document_id       uuid NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
        chunk_index       int  NOT NULL,
        chunk_type        chunk_type NOT NULL DEFAULT 'text',
        text              text NOT NULL,
        contextual_header text,                      -- LLM-generated situating context
        page_number       int,
        bbox              jsonb,                     -- region for citation highlighting
        token_count       int,
        language          text NOT NULL DEFAULT 'simple',
        custom_metadata   jsonb NOT NULL DEFAULT '{}',
        created_at        timestamptz NOT NULL DEFAULT now(),
        UNIQUE (document_id, chunk_index),
        tsv tsvector GENERATED ALWAYS AS (
            to_tsvector(
                CASE language
                    WHEN 'arabic'  THEN 'arabic'::regconfig
                    WHEN 'french'  THEN 'french'::regconfig
                    WHEN 'english' THEN 'english'::regconfig
                    ELSE 'simple'::regconfig
                END,
                coalesce(contextual_header, '') || ' ' || text
            )
        ) STORED
    )
    """,
    "CREATE INDEX chunks_env_coll_idx ON chunks (env_id, collection_id)",
    "CREATE INDEX chunks_tsv_gin ON chunks USING gin (tsv)",
)

EMBEDDING_SPACES = (
    """
    CREATE TABLE embedding_spaces (
        id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        org_id        uuid NOT NULL,
        env_id        uuid NOT NULL,
        collection_id uuid NOT NULL REFERENCES collections(id) ON DELETE CASCADE,
        model_id      text NOT NULL,                -- e.g. 'baai/bge-m3'
        dims          int  NOT NULL,
        status        space_status NOT NULL DEFAULT 'building',
        created_at    timestamptz NOT NULL DEFAULT now(),
        activated_at  timestamptz
    )
    """,
    "CREATE INDEX embedding_spaces_coll_idx ON embedding_spaces (collection_id, status)",
    """
    ALTER TABLE collections
        ADD CONSTRAINT collections_active_space_fk
        FOREIGN KEY (active_space_id) REFERENCES embedding_spaces(id)
    """,
)

CHUNK_EMBEDDINGS = (
    """
    CREATE TABLE chunk_embeddings (
        chunk_id   uuid NOT NULL REFERENCES chunks(id)           ON DELETE CASCADE,
        space_id   uuid NOT NULL REFERENCES embedding_spaces(id) ON DELETE CASCADE,
        org_id     uuid NOT NULL,                   -- denormalized for uniform RLS
        env_id     uuid NOT NULL,
        embedding  vector NOT NULL,
        created_at timestamptz NOT NULL DEFAULT now(),
        PRIMARY KEY (chunk_id, space_id)
    )
    """,
    "CREATE INDEX chunk_embeddings_space_idx ON chunk_embeddings (space_id)",
)

CHUNK_RELATIONS = (
    """
    CREATE TABLE chunk_relations (
        from_chunk_id  uuid NOT NULL REFERENCES chunks(id) ON DELETE CASCADE,
        to_chunk_id    uuid NOT NULL REFERENCES chunks(id) ON DELETE CASCADE,
        org_id         uuid NOT NULL,
        env_id         uuid NOT NULL,
        relation_type  text NOT NULL,               -- 'continues' | 'references' | ...
        created_at     timestamptz NOT NULL DEFAULT now(),
        PRIMARY KEY (from_chunk_id, to_chunk_id, relation_type)
    )
    """,
)

JOBS = (
    """
    CREATE TABLE jobs (
        id               uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        org_id           uuid NOT NULL,
        env_id           uuid NOT NULL,
        collection_id    uuid REFERENCES collections(id) ON DELETE SET NULL,
        kind             job_kind   NOT NULL,
        status           job_status NOT NULL DEFAULT 'queued',
        processing_type  processing_type,           -- null for non-index kinds
        params           jsonb NOT NULL DEFAULT '{}',
        progress_message text,
        files_total      int NOT NULL DEFAULT 0,
        files_indexed    int NOT NULL DEFAULT 0,
        files_failed     int NOT NULL DEFAULT 0,
        error_reason     text,
        created_at       timestamptz NOT NULL DEFAULT now(),
        started_at       timestamptz,
        finished_at      timestamptz
    )
    """,
    """
    CREATE INDEX jobs_env_status_idx ON jobs (env_id, status)
        WHERE status IN ('queued', 'running')
    """,
    """
    CREATE TABLE job_items (
        id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        job_id        uuid NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
        org_id        uuid NOT NULL,
        env_id        uuid NOT NULL,
        document_id   uuid REFERENCES documents(id) ON DELETE SET NULL,
        source_ref    text NOT NULL,                -- s3 key / filename being processed
        status        job_item_status NOT NULL DEFAULT 'pending',
        error_reason  text,
        attempts      int NOT NULL DEFAULT 0,       -- per-item retry, not per-job
        started_at    timestamptz,
        finished_at   timestamptz
    )
    """,
    "CREATE INDEX job_items_job_status_idx ON job_items (job_id, status)",
)

PARSERS = (
    """
    CREATE TABLE parsers (
        id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        org_id       uuid NOT NULL,
        env_id       uuid NOT NULL,
        name         text NOT NULL,
        description  text,
        storage_key  text NOT NULL,                 -- the .js source lives in storage
        created_at   timestamptz NOT NULL DEFAULT now(),
        updated_at   timestamptz NOT NULL DEFAULT now(),
        UNIQUE (env_id, name)
    )
    """,
    """
    ALTER TABLE collections
        ADD CONSTRAINT collections_parser_fk
        FOREIGN KEY (parser_id) REFERENCES parsers(id) ON DELETE SET NULL
    """,
)

EVALUATIONS = (
    """
    CREATE TABLE eval_suites (
        id             uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        org_id         uuid NOT NULL,
        env_id         uuid NOT NULL,
        collection_id  uuid NOT NULL REFERENCES collections(id) ON DELETE CASCADE,
        name           text NOT NULL,
        created_at     timestamptz NOT NULL DEFAULT now(),
        UNIQUE (collection_id, name)
    )
    """,
    """
    CREATE TABLE eval_questions (
        id                 uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        suite_id           uuid NOT NULL REFERENCES eval_suites(id) ON DELETE CASCADE,
        org_id             uuid NOT NULL,
        env_id             uuid NOT NULL,
        question           text NOT NULL,
        expected_answer    text,
        expected_document  uuid REFERENCES documents(id) ON DELETE SET NULL,
        expected_page      int,
        category           text,
        language           text,
        created_at         timestamptz NOT NULL DEFAULT now()
    )
    """,
    """
    CREATE TABLE eval_runs (
        id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        suite_id      uuid NOT NULL REFERENCES eval_suites(id) ON DELETE CASCADE,
        org_id        uuid NOT NULL,
        env_id        uuid NOT NULL,
        model_config  jsonb NOT NULL,               -- exact model ids: reproducibility
        metrics       jsonb,                        -- recall@k, mrr, latency...
        status        job_status NOT NULL DEFAULT 'queued',
        created_at    timestamptz NOT NULL DEFAULT now(),
        finished_at   timestamptz
    )
    """,
)

OBSERVABILITY = (
    """
    CREATE TABLE query_logs (
        id             uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        org_id         uuid NOT NULL,
        env_id         uuid NOT NULL,
        collection_id  uuid,
        api_key_id     uuid REFERENCES api_keys(id) ON DELETE SET NULL,
        query_text     text NOT NULL,
        latency_ms     int,
        result_count   int,
        top_score      real,
        refused        boolean NOT NULL DEFAULT false,
        generated      boolean NOT NULL DEFAULT false,
        created_at     timestamptz NOT NULL DEFAULT now()
    )
    """,
    "CREATE INDEX query_logs_env_time_idx ON query_logs (env_id, created_at DESC)",
    "CREATE INDEX query_logs_key_time_idx ON query_logs (api_key_id, created_at DESC)",
    """
    CREATE TABLE idempotency_keys (
        api_key_id    uuid NOT NULL REFERENCES api_keys(id) ON DELETE CASCADE,
        idem_key      text NOT NULL,
        request_hash  text NOT NULL,                -- reject same key + different body
        response      jsonb,
        created_at    timestamptz NOT NULL DEFAULT now(),
        expires_at    timestamptz NOT NULL DEFAULT now() + interval '24 hours',
        PRIMARY KEY (api_key_id, idem_key)
    )
    """,
    "CREATE INDEX idempotency_expiry_idx ON idempotency_keys (expires_at)",
)

APP_ROLE = (
    """
    DO $$
    BEGIN
        IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'app_rw') THEN
            CREATE ROLE app_rw LOGIN;
        END IF;
    END $$
    """,
    "GRANT USAGE ON SCHEMA public TO app_rw",
    "GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO app_rw",
    """
    ALTER DEFAULT PRIVILEGES IN SCHEMA public
        GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO app_rw
    """,
)

TENANT_PREDICATE = "env_id = nullif(current_setting('app.env_id', true), '')::uuid"


def _vector_available() -> bool:
    return bool(
        op.get_bind()
        .execute(
            sa.text("SELECT EXISTS (SELECT 1 FROM pg_available_extensions WHERE name = 'vector')")
        )
        .scalar()
    )


def upgrade() -> None:
    vector_available = _vector_available()

    extensions = ("CREATE EXTENSION IF NOT EXISTS pgcrypto",)
    if vector_available:
        extensions = ("CREATE EXTENSION IF NOT EXISTS vector", *extensions)

    embedding_spaces = EMBEDDING_SPACES + (CHUNK_EMBEDDINGS if vector_available else ())
    rls_tables = RLS_TABLES + (PGVECTOR_TABLES if vector_available else ())

    statements = (
        *extensions,
        *ENUMS,
        *MANAGEMENT_PLANE,
        *DATA_PLANE,
        *embedding_spaces,
        *CHUNK_RELATIONS,
        *JOBS,
        *PARSERS,
        *EVALUATIONS,
        *OBSERVABILITY,
        *APP_ROLE,
    )
    for statement in statements:
        op.execute(statement)

    for table in rls_tables:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY tenant_isolation ON {table} "
            f"USING ({TENANT_PREDICATE}) WITH CHECK ({TENANT_PREDICATE})"
        )


def downgrade() -> None:
    for table in (*RLS_TABLES, *PGVECTOR_TABLES):
        op.execute(f"DROP POLICY IF EXISTS tenant_isolation ON {table}")

    op.execute("DROP TRIGGER IF EXISTS collections_name_immutable ON collections")
    op.execute("DROP FUNCTION IF EXISTS forbid_collection_rename()")

    for table in (*ALL_TABLES, *PGVECTOR_ALL_TABLES):
        op.execute(f"DROP TABLE IF EXISTS {table} CASCADE")

    for enum in ENUM_TYPES:
        op.execute(f"DROP TYPE IF EXISTS {enum}")
