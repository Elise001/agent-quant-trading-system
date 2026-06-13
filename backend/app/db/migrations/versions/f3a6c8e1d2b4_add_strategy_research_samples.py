"""add strategy research samples

Revision ID: f3a6c8e1d2b4
Revises: e4a8c2f19b70
Create Date: 2026-06-12 22:30:00
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "f3a6c8e1d2b4"
down_revision = "e4a8c2f19b70"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "strategy_research_samples",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("sample_id", sa.String(length=64), nullable=False),
        sa.Column("strategy_key", sa.String(length=64), nullable=False),
        sa.Column("strategy_version", sa.String(length=32), nullable=False),
        sa.Column("symbol", sa.String(length=32), nullable=False),
        sa.Column("signal_date", sa.Date(), nullable=False),
        sa.Column("mature_date", sa.Date(), nullable=False),
        sa.Column("source_type", sa.String(length=32), nullable=False),
        sa.Column("reference_price", sa.Float(), nullable=False),
        sa.Column("return_1d", sa.Float()),
        sa.Column("return_3d", sa.Float()),
        sa.Column("return_5d", sa.Float()),
        sa.Column("return_10d", sa.Float()),
        sa.Column("return_20d", sa.Float()),
        sa.Column("mfe_pct", sa.Float()),
        sa.Column("mae_pct", sa.Float()),
        sa.Column("first_hit", sa.String(length=32)),
        sa.Column("score", sa.Float(), nullable=False),
        sa.Column("details_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("sample_id", name="uq_strategy_research_samples_sample_id"),
        sa.UniqueConstraint(
            "strategy_key",
            "strategy_version",
            "symbol",
            "signal_date",
            "source_type",
            name="uq_strategy_research_sample_identity",
        ),
    )
    for column in ("sample_id", "strategy_key", "symbol", "signal_date", "mature_date", "source_type"):
        op.create_index(f"ix_strategy_research_samples_{column}", "strategy_research_samples", [column])


def downgrade() -> None:
    op.drop_table("strategy_research_samples")
