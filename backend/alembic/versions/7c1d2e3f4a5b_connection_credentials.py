"""connection credentials

Stores encrypted credentials (not a DSN) and drops the unused catalog snapshot column:
catalogs are cached in memory per connection and re-read on refresh.

Revision ID: 7c1d2e3f4a5b
Revises: be8917962125
Create Date: 2026-12-26 22:10:00

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "7c1d2e3f4a5b"
down_revision: str | Sequence[str] | None = "be8917962125"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.alter_column("connections", "dsn_encrypted", new_column_name="credentials_encrypted")
    op.drop_column("connections", "catalog")


def downgrade() -> None:
    op.add_column("connections", sa.Column("catalog", sa.JSON(), nullable=True))
    op.alter_column("connections", "credentials_encrypted", new_column_name="dsn_encrypted")
