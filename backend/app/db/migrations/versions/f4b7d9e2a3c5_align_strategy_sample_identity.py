"""align strategy sample identity index

Revision ID: f4b7d9e2a3c5
Revises: f3a6c8e1d2b4
Create Date: 2026-06-12 22:45:00
"""

from alembic import op

revision = "f4b7d9e2a3c5"
down_revision = "f3a6c8e1d2b4"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_constraint(
        "uq_strategy_research_samples_sample_id",
        "strategy_research_samples",
        type_="unique",
    )
    op.drop_index("ix_strategy_research_samples_sample_id", table_name="strategy_research_samples")
    op.create_index(
        "ix_strategy_research_samples_sample_id",
        "strategy_research_samples",
        ["sample_id"],
        unique=True,
    )


def downgrade() -> None:
    op.drop_index("ix_strategy_research_samples_sample_id", table_name="strategy_research_samples")
    op.create_index(
        "ix_strategy_research_samples_sample_id",
        "strategy_research_samples",
        ["sample_id"],
        unique=False,
    )
    op.create_unique_constraint(
        "uq_strategy_research_samples_sample_id",
        "strategy_research_samples",
        ["sample_id"],
    )
