"""drop codex strategy experiment tables

Revision ID: 3a5c7e9d1f24
Revises: 2d4f6a8c0b12
Create Date: 2026-06-28
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "3a5c7e9d1f24"
down_revision: str | None = "2d4f6a8c0b12"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _jsonb():
    return postgresql.JSONB().with_variant(sa.JSON(), "sqlite")


def upgrade() -> None:
    for table in (
        "codex_strategy_experiment_features",
        "codex_strategy_experiment_results_v2",
        "codex_strategy_experiment_results",
        "codex_strategy_experiment_breadth",
    ):
        op.drop_table(table, if_exists=True)


def downgrade() -> None:
    op.create_table(
        "codex_strategy_experiment_breadth",
        sa.Column("trade_date", sa.Date(), nullable=True),
        sa.Column("breadth_ma20", sa.Numeric(), nullable=True),
        sa.Column("breadth_ret60", sa.Numeric(), nullable=True),
        sa.Column("sample_count", sa.BigInteger(), nullable=True),
    )
    op.create_index(
        "codex_strategy_experiment_breadth_date_idx",
        "codex_strategy_experiment_breadth",
        ["trade_date"],
        unique=True,
    )
    for table_name in ("codex_strategy_experiment_results", "codex_strategy_experiment_results_v2"):
        op.create_table(
            table_name,
            sa.Column("id", sa.BigInteger(), primary_key=True, nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
            sa.Column("strategy", sa.Text(), nullable=False),
            sa.Column("hold_days", sa.Integer(), nullable=False),
            sa.Column("top_n", sa.Integer(), nullable=False),
            sa.Column("params", _jsonb(), nullable=False),
            sa.Column("train", _jsonb(), nullable=False),
            sa.Column("oos", _jsonb(), nullable=False),
            sa.Column("objective", sa.Float(), nullable=False),
        )
    op.create_table(
        "codex_strategy_experiment_features",
        sa.Column("symbol", sa.String(length=32), nullable=True),
        sa.Column("trade_date", sa.Date(), nullable=True),
        sa.Column("close", sa.Float(), nullable=True),
        sa.Column("amount20", sa.Float(), nullable=True),
        sa.Column("high20p", sa.Float(), nullable=True),
        sa.Column("high60p", sa.Float(), nullable=True),
        sa.Column("low20p", sa.Float(), nullable=True),
        sa.Column("low60p", sa.Float(), nullable=True),
        sa.Column("ma20", sa.Float(), nullable=True),
        sa.Column("ma50", sa.Float(), nullable=True),
        sa.Column("ret10", sa.Float(), nullable=True),
        sa.Column("ret20", sa.Float(), nullable=True),
        sa.Column("ret60", sa.Float(), nullable=True),
        sa.Column("ret120", sa.Float(), nullable=True),
        sa.Column("vol20", sa.Float(), nullable=True),
        sa.Column("vol60", sa.Float(), nullable=True),
        sa.Column("drawdown60", sa.Float(), nullable=True),
        sa.Column("pos60", sa.Float(), nullable=True),
        sa.Column("volratio20", sa.Float(), nullable=True),
        sa.Column("net_5", sa.Float(), nullable=True),
        sa.Column("net_10", sa.Float(), nullable=True),
        sa.Column("net_20", sa.Float(), nullable=True),
        sa.Column("ret20_rank", sa.Float(), nullable=True),
        sa.Column("ret60_rank", sa.Float(), nullable=True),
        sa.Column("ret120_rank", sa.Float(), nullable=True),
        sa.Column("vol20_rank", sa.Float(), nullable=True),
        sa.Column("vol60_rank", sa.Float(), nullable=True),
        sa.Column("amount20_rank", sa.Float(), nullable=True),
        sa.Column("pos60_rank", sa.Float(), nullable=True),
        sa.Column("volratio20_rank", sa.Float(), nullable=True),
    )
    op.create_index("codex_strategy_experiment_features_date_idx", "codex_strategy_experiment_features", ["trade_date"])
    op.create_index("codex_strategy_experiment_features_symbol_idx", "codex_strategy_experiment_features", ["symbol"])
