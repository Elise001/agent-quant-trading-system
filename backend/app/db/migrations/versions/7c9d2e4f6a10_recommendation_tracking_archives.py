"""recommendation tracking archives

Revision ID: 7c9d2e4f6a10
Revises: 1a2b3c4d5e6f
Create Date: 2026-06-10
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "7c9d2e4f6a10"
down_revision: str | None = "1a2b3c4d5e6f"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _jsonb() -> postgresql.JSONB:
    return postgresql.JSONB(astext_type=sa.Text())


def upgrade() -> None:
    op.add_column("decisions", sa.Column("archived_at", sa.DateTime(), nullable=True))
    op.add_column("decisions", sa.Column("archived_reason", sa.Text(), nullable=True))
    op.create_index("ix_decisions_archived_at", "decisions", ["archived_at"])

    op.add_column(
        "recommendation_performance",
        sa.Column("source_module", sa.String(length=64), nullable=False, server_default="WORKBENCH"),
    )
    op.add_column("recommendation_performance", sa.Column("source_phase", sa.String(length=64), nullable=True))
    op.add_column("recommendation_performance", sa.Column("source_run_id", sa.String(length=64), nullable=True))
    op.add_column("recommendation_performance", sa.Column("source_ref_json", _jsonb(), nullable=True))
    op.add_column("recommendation_performance", sa.Column("recommendation_reason_json", _jsonb(), nullable=True))
    op.add_column("recommendation_performance", sa.Column("archived_at", sa.DateTime(), nullable=True))
    op.add_column("recommendation_performance", sa.Column("archived_reason", sa.Text(), nullable=True))
    op.create_index("ix_recommendation_performance_source_module", "recommendation_performance", ["source_module"])
    op.create_index("ix_recommendation_performance_source_run_id", "recommendation_performance", ["source_run_id"])
    op.create_index("ix_recommendation_performance_archived_at", "recommendation_performance", ["archived_at"])
    op.alter_column("recommendation_performance", "source_module", server_default=None)


def downgrade() -> None:
    op.drop_index("ix_recommendation_performance_archived_at", table_name="recommendation_performance")
    op.drop_index("ix_recommendation_performance_source_run_id", table_name="recommendation_performance")
    op.drop_index("ix_recommendation_performance_source_module", table_name="recommendation_performance")
    op.drop_column("recommendation_performance", "archived_reason")
    op.drop_column("recommendation_performance", "archived_at")
    op.drop_column("recommendation_performance", "recommendation_reason_json")
    op.drop_column("recommendation_performance", "source_ref_json")
    op.drop_column("recommendation_performance", "source_run_id")
    op.drop_column("recommendation_performance", "source_phase")
    op.drop_column("recommendation_performance", "source_module")

    op.drop_index("ix_decisions_archived_at", table_name="decisions")
    op.drop_column("decisions", "archived_reason")
    op.drop_column("decisions", "archived_at")
