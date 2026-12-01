from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


ALL_TABLES = ("refresh_tokens",)

RLS_TABLES: tuple[str, ...] = ()

DROPPED_TABLES: tuple[str, ...] = ()


def upgrade() -> None:
    op.create_table(
        "refresh_tokens",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.Column("token_hash", sa.Text(), nullable=False),
        sa.Column(
            "created_at",
            postgresql.TIMESTAMP(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("expires_at", postgresql.TIMESTAMP(timezone=True), nullable=False),
        sa.Column("revoked_at", postgresql.TIMESTAMP(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(
            ["org_id"],
            ["organizations.id"],
            name=op.f("refresh_tokens_org_id_fkey"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("refresh_tokens_user_id_fkey"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("refresh_tokens_pkey")),
    )
    op.create_index("refresh_tokens_expiry_idx", "refresh_tokens", ["expires_at"], unique=False)
    op.create_index("refresh_tokens_hash_uq", "refresh_tokens", ["token_hash"], unique=True)
    op.create_index("refresh_tokens_user_idx", "refresh_tokens", ["user_id"], unique=False)

    op.add_column("users", sa.Column("name", sa.Text(), nullable=True))
    op.add_column(
        "users",
        sa.Column(
            "must_change_password", sa.Boolean(), server_default=sa.text("false"), nullable=False
        ),
    )
    op.add_column(
        "users", sa.Column("last_login_at", postgresql.TIMESTAMP(timezone=True), nullable=True)
    )

    op.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON refresh_tokens TO app_rw")


def downgrade() -> None:
    op.drop_column("users", "last_login_at")
    op.drop_column("users", "must_change_password")
    op.drop_column("users", "name")
    op.drop_index("refresh_tokens_user_idx", table_name="refresh_tokens")
    op.drop_index("refresh_tokens_hash_uq", table_name="refresh_tokens")
    op.drop_index("refresh_tokens_expiry_idx", table_name="refresh_tokens")
    op.drop_table("refresh_tokens")
