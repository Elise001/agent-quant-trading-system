"""add structured strategy route columns

Revision ID: 0b2c4d6e8f10
Revises: e8b4c6d2a1f0
Create Date: 2026-06-19
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0b2c4d6e8f10"
down_revision: str | None = "e8b4c6d2a1f0"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    for table in ("trade_theses", "strategy_research_samples"):
        op.add_column(table, sa.Column("strategy_family", sa.String(length=64), nullable=True))
        op.add_column(table, sa.Column("route_regime", sa.String(length=32), nullable=True))
        op.add_column(table, sa.Column("filter_version", sa.String(length=32), nullable=True))
        op.add_column(table, sa.Column("market_breadth_60", sa.Float(), nullable=True))
        op.create_index(f"ix_{table}_strategy_family", table, ["strategy_family"], unique=False)
        op.create_index(f"ix_{table}_route_regime", table, ["route_regime"], unique=False)
        op.create_index(f"ix_{table}_filter_version", table, ["filter_version"], unique=False)

    op.execute(
        """
        UPDATE trade_theses
        SET strategy_family = strategy_key,
            route_regime = features_json #>> '{strategy_context,route_regime}',
            filter_version = strategy_version,
            market_breadth_60 = NULLIF(features_json #>> '{strategy_context,market_breadth_60}', '')::double precision
        WHERE strategy_family IS NULL
        """
    )
    op.execute(
        """
        UPDATE strategy_research_samples
        SET strategy_family = strategy_key,
            route_regime = details_json ->> 'route_regime',
            filter_version = strategy_version,
            market_breadth_60 = NULLIF(details_json ->> 'market_breadth_60', '')::double precision
        WHERE strategy_family IS NULL
        """
    )


def downgrade() -> None:
    for table in ("strategy_research_samples", "trade_theses"):
        op.drop_index(f"ix_{table}_filter_version", table_name=table)
        op.drop_index(f"ix_{table}_route_regime", table_name=table)
        op.drop_index(f"ix_{table}_strategy_family", table_name=table)
        op.drop_column(table, "market_breadth_60")
        op.drop_column(table, "filter_version")
        op.drop_column(table, "route_regime")
        op.drop_column(table, "strategy_family")
