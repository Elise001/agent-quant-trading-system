"""drop unused market_snapshots table

Revision ID: 4b6c8d2e9f10
Revises: 2b8f6c1d9e40
Create Date: 2026-06-11 00:00:00.000000
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision = "4b6c8d2e9f10"
down_revision = "2b8f6c1d9e40"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_index(op.f("ix_market_snapshots_trade_date"), table_name="market_snapshots")
    op.drop_index(op.f("ix_market_snapshots_symbol"), table_name="market_snapshots")
    op.drop_table("market_snapshots")


def downgrade() -> None:
    op.create_table(
        "market_snapshots",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("symbol", sa.String(length=32), nullable=False),
        sa.Column("asset_type", sa.String(length=32), nullable=False),
        sa.Column("timeframe", sa.String(length=16), nullable=False),
        sa.Column("trade_date", sa.Date(), nullable=False),
        sa.Column("open", sa.Float(), nullable=True),
        sa.Column("high", sa.Float(), nullable=True),
        sa.Column("low", sa.Float(), nullable=True),
        sa.Column("close", sa.Float(), nullable=True),
        sa.Column("volume", sa.Float(), nullable=True),
        sa.Column("amount", sa.Float(), nullable=True),
        sa.Column("source", sa.String(length=64), nullable=False),
        sa.Column("raw_data_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_market_snapshots_symbol"), "market_snapshots", ["symbol"], unique=False)
    op.create_index(op.f("ix_market_snapshots_trade_date"), "market_snapshots", ["trade_date"], unique=False)
