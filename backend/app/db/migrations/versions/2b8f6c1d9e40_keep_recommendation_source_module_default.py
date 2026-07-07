"""keep recommendation source module default

Revision ID: 2b8f6c1d9e40
Revises: 7c9d2e4f6a10
Create Date: 2026-06-10
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "2b8f6c1d9e40"
down_revision: str | None = "7c9d2e4f6a10"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        "update recommendation_performance "
        "set source_module = 'WORKBENCH' "
        "where source_module is null"
    )
    op.alter_column(
        "recommendation_performance",
        "source_module",
        existing_type=sa.String(length=64),
        nullable=False,
        server_default="WORKBENCH",
    )


def downgrade() -> None:
    op.alter_column(
        "recommendation_performance",
        "source_module",
        existing_type=sa.String(length=64),
        nullable=False,
        server_default=None,
    )
