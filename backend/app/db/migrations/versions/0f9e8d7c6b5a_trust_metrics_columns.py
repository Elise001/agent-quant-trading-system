"""add trust metric columns

Revision ID: 0f9e8d7c6b5a
Revises: f8a7c6d5e4b3
Create Date: 2026-06-09 00:00:00.000000
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql
from sqlalchemy.sql.type_api import TypeEngine


revision: str = "0f9e8d7c6b5a"
down_revision: Union[str, None] = "f8a7c6d5e4b3"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _jsonb() -> TypeEngine:
    return postgresql.JSONB().with_variant(sa.JSON(), "sqlite")


def upgrade() -> None:
    op.add_column("market_packets", sa.Column("data_freshness_json", _jsonb(), nullable=True))
    op.add_column("risk_arbitrations", sa.Column("data_freshness_constraints_json", _jsonb(), nullable=True))
    op.add_column("decisions", sa.Column("data_freshness_json", _jsonb(), nullable=True))
    op.add_column("decisions", sa.Column("ml_signal_summary_json", _jsonb(), nullable=True))
    op.add_column("decisions", sa.Column("decision_constraints_json", _jsonb(), nullable=True))
    op.add_column("market_daily_quotes", sa.Column("moneyflow_source", sa.String(length=64), nullable=True))
    op.add_column("market_daily_quotes", sa.Column("moneyflow_trade_date", sa.Date(), nullable=True))
    op.add_column("market_daily_quotes", sa.Column("moneyflow_freshness_status", sa.String(length=32), nullable=True))
    op.create_index("ix_market_daily_quotes_moneyflow_trade_date", "market_daily_quotes", ["moneyflow_trade_date"], unique=False)
    op.create_index("ix_market_daily_quotes_moneyflow_source", "market_daily_quotes", ["moneyflow_source"], unique=False)
    for column in (
        "benchmark_return_1d",
        "benchmark_return_3d",
        "benchmark_return_5d",
        "excess_return_1d",
        "excess_return_3d",
        "excess_return_5d",
        "adjusted_excess_return_1d",
        "adjusted_excess_return_3d",
        "adjusted_excess_return_5d",
        "cost_rate",
    ):
        op.add_column("recommendation_performance", sa.Column(column, sa.Float(), nullable=True))
    op.add_column("recommendation_performance", sa.Column("hit_policy", sa.String(length=64), nullable=True))
    op.create_index("ix_recommendation_performance_hit_policy", "recommendation_performance", ["hit_policy"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_recommendation_performance_hit_policy", table_name="recommendation_performance")
    op.drop_column("recommendation_performance", "hit_policy")
    for column in (
        "cost_rate",
        "adjusted_excess_return_5d",
        "adjusted_excess_return_3d",
        "adjusted_excess_return_1d",
        "excess_return_5d",
        "excess_return_3d",
        "excess_return_1d",
        "benchmark_return_5d",
        "benchmark_return_3d",
        "benchmark_return_1d",
    ):
        op.drop_column("recommendation_performance", column)
    op.drop_index("ix_market_daily_quotes_moneyflow_source", table_name="market_daily_quotes")
    op.drop_index("ix_market_daily_quotes_moneyflow_trade_date", table_name="market_daily_quotes")
    op.drop_column("market_daily_quotes", "moneyflow_freshness_status")
    op.drop_column("market_daily_quotes", "moneyflow_trade_date")
    op.drop_column("market_daily_quotes", "moneyflow_source")
    op.drop_column("decisions", "decision_constraints_json")
    op.drop_column("decisions", "ml_signal_summary_json")
    op.drop_column("decisions", "data_freshness_json")
    op.drop_column("risk_arbitrations", "data_freshness_constraints_json")
    op.drop_column("market_packets", "data_freshness_json")
