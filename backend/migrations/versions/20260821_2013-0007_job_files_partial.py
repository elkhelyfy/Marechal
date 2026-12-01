from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0007"
down_revision: str | None = "0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


ALL_TABLES: tuple[str, ...] = ()
RLS_TABLES: tuple[str, ...] = ()
DROPPED_TABLES: tuple[str, ...] = ()


def upgrade() -> None:
    op.add_column(
        "jobs",
        sa.Column("files_partial", sa.Integer(), nullable=False, server_default=sa.text("'0'")),
    )


def downgrade() -> None:
    op.drop_column("jobs", "files_partial")
