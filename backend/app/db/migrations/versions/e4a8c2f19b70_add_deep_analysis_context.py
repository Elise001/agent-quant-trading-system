"""add deep analysis context

Revision ID: e4a8c2f19b70
Revises: d16f5525eb99
Create Date: 2026-06-12 21:10:00
"""

import sqlalchemy as sa
from alembic import op

revision = "e4a8c2f19b70"
down_revision = "d16f5525eb99"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "deep_analyses",
        sa.Column("context_text", sa.Text(), server_default="", nullable=False),
    )
    op.alter_column("deep_analyses", "context_text", server_default=None)


def downgrade() -> None:
    op.drop_column("deep_analyses", "context_text")
