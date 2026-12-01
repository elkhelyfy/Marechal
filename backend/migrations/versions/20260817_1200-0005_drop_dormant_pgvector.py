from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0005"
down_revision: str | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


RLS_TABLES: tuple[str, ...] = ()
ALL_TABLES: tuple[str, ...] = ()
DROPPED_TABLES = ("chunk_embeddings",)

TSV_EXPRESSION = """to_tsvector(
        CASE language
            WHEN 'arabic'  THEN 'arabic'::regconfig
            WHEN 'french'  THEN 'french'::regconfig
            WHEN 'english' THEN 'english'::regconfig
            ELSE 'simple'::regconfig
        END,
        coalesce(contextual_header, '') || ' ' || text
    )"""

TENANT_PREDICATE = (
    "env_id = nullif(current_setting('app.env_id', true), '')::uuid"
    " OR env_id = nullif(current_setting('app.promote_env_id', true), '')::uuid"
)

UPGRADE_STATEMENTS = (
    "DROP TABLE IF EXISTS chunk_embeddings",
    "DROP INDEX IF EXISTS chunks_tsv_gin",
    "ALTER TABLE chunks DROP COLUMN IF EXISTS tsv",
    "ALTER TABLE chunks DROP COLUMN IF EXISTS language",
    "DROP EXTENSION IF EXISTS vector",
)

DOWNGRADE_STATEMENTS = (
    "CREATE EXTENSION IF NOT EXISTS vector",
    "ALTER TABLE chunks ADD COLUMN language text NOT NULL DEFAULT 'simple'",
    f"ALTER TABLE chunks ADD COLUMN tsv tsvector GENERATED ALWAYS AS ({TSV_EXPRESSION}) STORED",
    "CREATE INDEX chunks_tsv_gin ON chunks USING gin (tsv)",
    """
    CREATE TABLE chunk_embeddings (
        chunk_id   uuid NOT NULL REFERENCES chunks(id)           ON DELETE CASCADE,
        space_id   uuid NOT NULL REFERENCES embedding_spaces(id) ON DELETE CASCADE,
        org_id     uuid NOT NULL,
        env_id     uuid NOT NULL,
        embedding  vector NOT NULL,
        created_at timestamptz NOT NULL DEFAULT now(),
        PRIMARY KEY (chunk_id, space_id)
    )
    """,
    "CREATE INDEX chunk_embeddings_space_idx ON chunk_embeddings (space_id)",
    "ALTER TABLE chunk_embeddings ENABLE ROW LEVEL SECURITY",
    "ALTER TABLE chunk_embeddings FORCE ROW LEVEL SECURITY",
    (
        "CREATE POLICY tenant_isolation ON chunk_embeddings "
        f"USING ({TENANT_PREDICATE}) WITH CHECK ({TENANT_PREDICATE})"
    ),
    "GRANT SELECT, INSERT, UPDATE, DELETE ON chunk_embeddings TO app_rw",
)


def upgrade() -> None:
    for statement in UPGRADE_STATEMENTS:
        op.execute(statement)


def downgrade() -> None:
    for statement in DOWNGRADE_STATEMENTS:
        op.execute(statement)
