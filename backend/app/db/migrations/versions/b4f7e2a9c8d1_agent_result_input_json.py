"""agent result input json

Revision ID: b4f7e2a9c8d1
Revises: 9d7a2c4f1b30
Create Date: 2026-05-31
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "b4f7e2a9c8d1"
down_revision = "9d7a2c4f1b30"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "agent_results",
        sa.Column("input_json", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("agent_results", "input_json")
