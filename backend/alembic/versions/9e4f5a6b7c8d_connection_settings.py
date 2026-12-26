"""connection settings: descriptions, hidden tables and columns, privacy switches

Revision ID: 9e4f5a6b7c8d
Revises: 7c1d2e3f4a5b
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "9e4f5a6b7c8d"
down_revision: str | None = "7c1d2e3f4a5b"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("connections", sa.Column("descriptions", sa.JSON(), nullable=False, server_default="{}"))
    op.add_column("connections", sa.Column("hidden", sa.JSON(), nullable=False, server_default="[]"))
    op.add_column("connections", sa.Column("send_samples", sa.Boolean(), nullable=False, server_default=sa.true()))
    op.add_column("connections", sa.Column("summarize", sa.Boolean(), nullable=False, server_default=sa.true()))


def downgrade() -> None:
    for column in ["summarize", "send_samples", "hidden", "descriptions"]:
        op.drop_column("connections", column)
