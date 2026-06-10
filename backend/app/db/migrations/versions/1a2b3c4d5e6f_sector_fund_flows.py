"""add sector fund flow cache

Revision ID: 1a2b3c4d5e6f
Revises: 0f9e8d7c6b5a
Create Date: 2026-06-09 00:00:00.000000
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql
from sqlalchemy.sql.type_api import TypeEngine


revision: str = "1a2b3c4d5e6f"
down_revision: Union[str, None] = "0f9e8d7c6b5a"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _jsonb() -> TypeEngine:
    return postgresql.JSONB().with_variant(sa.JSON(), "sqlite")


def upgrade() -> None:
    op.create_table(
        "sector_fund_flows",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("trade_date", sa.Date(), nullable=False),
        sa.Column("scope", sa.String(length=32), nullable=False),
        sa.Column("sector_code", sa.String(length=64), nullable=True),
        sa.Column("sector_name", sa.String(length=128), nullable=False),
        sa.Column("main_net_inflow", sa.Float(), nullable=True),
        sa.Column("net_buy_amount", sa.Float(), nullable=True),
        sa.Column("net_sell_amount", sa.Float(), nullable=True),
        sa.Column("change_pct", sa.Float(), nullable=True),
        sa.Column("latest_price", sa.Float(), nullable=True),
        sa.Column("leader_stock", sa.String(length=128), nullable=True),
        sa.Column("company_count", sa.Integer(), nullable=True),
        sa.Column("source", sa.String(length=64), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("raw_data_json", _jsonb(), nullable=False),
        sa.Column("fetched_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "trade_date",
            "scope",
            "sector_name",
            "source",
            name="uq_sector_fund_flows_date_scope_name_source",
        ),
    )
    op.create_index("ix_sector_fund_flows_sector_code", "sector_fund_flows", ["sector_code"], unique=False)
    op.create_index("ix_sector_fund_flows_sector_name", "sector_fund_flows", ["sector_name"], unique=False)
    op.create_index("ix_sector_fund_flows_scope", "sector_fund_flows", ["scope"], unique=False)
    op.create_index("ix_sector_fund_flows_source", "sector_fund_flows", ["source"], unique=False)
    op.create_index("ix_sector_fund_flows_status", "sector_fund_flows", ["status"], unique=False)
    op.create_index("ix_sector_fund_flows_trade_date", "sector_fund_flows", ["trade_date"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_sector_fund_flows_trade_date", table_name="sector_fund_flows")
    op.drop_index("ix_sector_fund_flows_status", table_name="sector_fund_flows")
    op.drop_index("ix_sector_fund_flows_source", table_name="sector_fund_flows")
    op.drop_index("ix_sector_fund_flows_scope", table_name="sector_fund_flows")
    op.drop_index("ix_sector_fund_flows_sector_name", table_name="sector_fund_flows")
    op.drop_index("ix_sector_fund_flows_sector_code", table_name="sector_fund_flows")
    op.drop_table("sector_fund_flows")
