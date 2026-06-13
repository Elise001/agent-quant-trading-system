"""add point in time market fields

Revision ID: c7a9e4d2b6f1
Revises: f5c8e1a3b6d9
Create Date: 2026-06-13 14:00:00
"""

import sqlalchemy as sa
from alembic import op

revision = "c7a9e4d2b6f1"
down_revision = "f5c8e1a3b6d9"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("symbol_universe", sa.Column("listed_on", sa.Date(), nullable=True))
    op.add_column("symbol_universe", sa.Column("delisted_on", sa.Date(), nullable=True))
    op.create_index("ix_symbol_universe_listed_on", "symbol_universe", ["listed_on"])
    op.create_index("ix_symbol_universe_delisted_on", "symbol_universe", ["delisted_on"])
    op.execute(
        """
        UPDATE symbol_universe
        SET listed_on = to_date(list_date, 'YYYYMMDD')
        WHERE list_date ~ '^[0-9]{8}$'
        """
    )

    op.add_column(
        "daily_bars",
        sa.Column("trade_status", sa.String(length=16), nullable=False, server_default="UNKNOWN"),
    )
    op.add_column("daily_bars", sa.Column("is_st", sa.Boolean(), nullable=True))
    op.create_index("ix_daily_bars_trade_status", "daily_bars", ["trade_status"])
    op.create_index("ix_daily_bars_is_st", "daily_bars", ["is_st"])
    op.alter_column("daily_bars", "trade_status", server_default=None)


def downgrade() -> None:
    op.drop_index("ix_daily_bars_is_st", table_name="daily_bars")
    op.drop_index("ix_daily_bars_trade_status", table_name="daily_bars")
    op.drop_column("daily_bars", "is_st")
    op.drop_column("daily_bars", "trade_status")
    op.drop_index("ix_symbol_universe_delisted_on", table_name="symbol_universe")
    op.drop_index("ix_symbol_universe_listed_on", table_name="symbol_universe")
    op.drop_column("symbol_universe", "delisted_on")
    op.drop_column("symbol_universe", "listed_on")
