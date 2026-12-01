from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


ALL_TABLES: tuple[str, ...] = ()
RLS_TABLES: tuple[str, ...] = ()
DROPPED_TABLES: tuple[str, ...] = ()


def upgrade() -> None:
    op.add_column("refresh_tokens", sa.Column("revoked_reason", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("refresh_tokens", "revoked_reason")
