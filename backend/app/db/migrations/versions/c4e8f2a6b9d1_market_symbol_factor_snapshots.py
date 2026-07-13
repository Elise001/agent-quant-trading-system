"""market symbol factor snapshots

Revision ID: c4e8f2a6b9d1
Revises: b2e4d6f8a1c9
Create Date: 2026-07-08 09:30:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "c4e8f2a6b9d1"
down_revision: str | None = "b2e4d6f8a1c9"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _json_type() -> sa.types.TypeEngine:
    return postgresql.JSONB().with_variant(sa.JSON(), "sqlite")


def upgrade() -> None:
    op.create_table(
        "market_symbol_factor_snapshots",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("symbol", sa.String(length=32), nullable=False),
        sa.Column("trade_date", sa.Date(), nullable=False),
        sa.Column("name", sa.String(length=128), nullable=True),
        sa.Column("sector", sa.String(length=128), nullable=True),
        sa.Column("close", sa.Float(), nullable=True),
        sa.Column("change_pct", sa.Float(), nullable=True),
        sa.Column("volume", sa.Float(), nullable=True),
        sa.Column("amount", sa.Float(), nullable=True),
        sa.Column("turnover_rate", sa.Float(), nullable=True),
        sa.Column("ma20", sa.Float(), nullable=True),
        sa.Column("ma50", sa.Float(), nullable=True),
        sa.Column("ma20_slope", sa.Float(), nullable=True),
        sa.Column("ma50_slope", sa.Float(), nullable=True),
        sa.Column("volume_ma60", sa.Float(), nullable=True),
        sa.Column("volume_ratio", sa.Float(), nullable=True),
        sa.Column("amount_rank", sa.Integer(), nullable=True),
        sa.Column("volume_rank", sa.Integer(), nullable=True),
        sa.Column("change_rank", sa.Integer(), nullable=True),
        sa.Column("composite_rank", sa.Integer(), nullable=True),
        sa.Column("composite_score", sa.Float(), nullable=True),
        sa.Column("structure_status", sa.String(length=32), nullable=False),
        sa.Column("evidence_authority", sa.String(length=32), nullable=False),
        sa.Column("evidence_json", _json_type(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("symbol", "trade_date", name="uq_market_symbol_factor_snapshots_symbol_date"),
    )
    op.create_index("ix_market_symbol_factor_snapshots_symbol", "market_symbol_factor_snapshots", ["symbol"])
    op.create_index("ix_market_symbol_factor_snapshots_trade_date", "market_symbol_factor_snapshots", ["trade_date"])
    op.create_index("ix_market_symbol_factor_snapshots_sector", "market_symbol_factor_snapshots", ["sector"])
    op.create_index(
        "ix_market_symbol_factor_snapshots_structure_status",
        "market_symbol_factor_snapshots",
        ["structure_status"],
    )
    op.create_index(
        "ix_market_symbol_factor_snapshots_evidence_authority",
        "market_symbol_factor_snapshots",
        ["evidence_authority"],
    )


def downgrade() -> None:
    op.drop_index("ix_market_symbol_factor_snapshots_evidence_authority", table_name="market_symbol_factor_snapshots")
    op.drop_index("ix_market_symbol_factor_snapshots_structure_status", table_name="market_symbol_factor_snapshots")
    op.drop_index("ix_market_symbol_factor_snapshots_sector", table_name="market_symbol_factor_snapshots")
    op.drop_index("ix_market_symbol_factor_snapshots_trade_date", table_name="market_symbol_factor_snapshots")
    op.drop_index("ix_market_symbol_factor_snapshots_symbol", table_name="market_symbol_factor_snapshots")
    op.drop_table("market_symbol_factor_snapshots")
