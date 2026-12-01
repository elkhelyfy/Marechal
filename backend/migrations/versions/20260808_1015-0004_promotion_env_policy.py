from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


RLS_TABLES = (
    "collections",
    "documents",
    "chunks",
    "chunk_embeddings",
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

ALL_TABLES: tuple[str, ...] = ()
DROPPED_TABLES: tuple[str, ...] = ()


def _predicate(*gucs: str) -> str:
    return " OR ".join(f"env_id = nullif(current_setting('{guc}', true), '')::uuid" for guc in gucs)


TENANT_PREDICATE = _predicate("app.env_id", "app.promote_env_id")
PREVIOUS_PREDICATE = _predicate("app.env_id")


def _tables() -> tuple[str, ...]:
    if (
        op.get_bind()
        .execute(
            sa.text("SELECT EXISTS (SELECT 1 FROM pg_available_extensions WHERE name = 'vector')")
        )
        .scalar()
    ):
        return RLS_TABLES
    return tuple(table for table in RLS_TABLES if table != "chunk_embeddings")


def _apply(predicate: str) -> None:
    for table in _tables():
        op.execute(f"DROP POLICY IF EXISTS tenant_isolation ON {table}")
        op.execute(
            f"CREATE POLICY tenant_isolation ON {table} "
            f"USING ({predicate}) WITH CHECK ({predicate})"
        )


def upgrade() -> None:
    _apply(TENANT_PREDICATE)


def downgrade() -> None:
    _apply(PREVIOUS_PREDICATE)
