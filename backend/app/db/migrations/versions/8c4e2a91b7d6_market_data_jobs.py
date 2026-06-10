"""market_data_jobs

Revision ID: 8c4e2a91b7d6
Revises: 3f2a7c9b1d04
Create Date: 2026-05-28 09:20:00.000000
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "8c4e2a91b7d6"
down_revision = "3f2a7c9b1d04"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "market_data_jobs",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("job_id", sa.String(length=64), nullable=False),
        sa.Column("job_type", sa.String(length=32), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("scope_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("total_count", sa.Integer(), nullable=False),
        sa.Column("success_count", sa.Integer(), nullable=False),
        sa.Column("failed_count", sa.Integer(), nullable=False),
        sa.Column("started_at", sa.DateTime(), nullable=True),
        sa.Column("finished_at", sa.DateTime(), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_market_data_jobs_job_id"), "market_data_jobs", ["job_id"], unique=True)
    op.create_index(op.f("ix_market_data_jobs_job_type"), "market_data_jobs", ["job_type"], unique=False)
    op.create_index(op.f("ix_market_data_jobs_status"), "market_data_jobs", ["status"], unique=False)

    op.create_table(
        "market_data_job_items",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("job_id", sa.String(length=64), nullable=False),
        sa.Column("symbol", sa.String(length=32), nullable=False),
        sa.Column("asset_type", sa.String(length=32), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("source", sa.String(length=64), nullable=True),
        sa.Column("context_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("started_at", sa.DateTime(), nullable=True),
        sa.Column("finished_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["job_id"], ["market_data_jobs.job_id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_market_data_job_items_job_id"), "market_data_job_items", ["job_id"], unique=False)
    op.create_index(op.f("ix_market_data_job_items_status"), "market_data_job_items", ["status"], unique=False)
    op.create_index(op.f("ix_market_data_job_items_symbol"), "market_data_job_items", ["symbol"], unique=False)

    op.create_table(
        "market_daily_quotes",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("symbol", sa.String(length=32), nullable=False),
        sa.Column("name", sa.String(length=128), nullable=True),
        sa.Column("asset_type", sa.String(length=32), nullable=False),
        sa.Column("trade_date", sa.Date(), nullable=False),
        sa.Column("latest_price", sa.Float(), nullable=True),
        sa.Column("change_pct", sa.Float(), nullable=True),
        sa.Column("market_cap", sa.Float(), nullable=True),
        sa.Column("turnover_amount", sa.Float(), nullable=True),
        sa.Column("main_net_inflow", sa.Float(), nullable=True),
        sa.Column("volume", sa.Float(), nullable=True),
        sa.Column("volume_ratio", sa.Float(), nullable=True),
        sa.Column("turnover_rate", sa.Float(), nullable=True),
        sa.Column("sector", sa.String(length=128), nullable=True),
        sa.Column("industry", sa.String(length=128), nullable=True),
        sa.Column("concept", sa.String(length=128), nullable=True),
        sa.Column("source", sa.String(length=64), nullable=False),
        sa.Column("raw_data_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("symbol", "asset_type", "trade_date", name="uq_market_daily_quotes_symbol_type_date"),
    )
    op.create_index(op.f("ix_market_daily_quotes_asset_type"), "market_daily_quotes", ["asset_type"], unique=False)
    op.create_index(op.f("ix_market_daily_quotes_concept"), "market_daily_quotes", ["concept"], unique=False)
    op.create_index(op.f("ix_market_daily_quotes_industry"), "market_daily_quotes", ["industry"], unique=False)
    op.create_index(op.f("ix_market_daily_quotes_sector"), "market_daily_quotes", ["sector"], unique=False)
    op.create_index(op.f("ix_market_daily_quotes_symbol"), "market_daily_quotes", ["symbol"], unique=False)
    op.create_index(op.f("ix_market_daily_quotes_trade_date"), "market_daily_quotes", ["trade_date"], unique=False)


def downgrade() -> None:
    op.drop_index(op.f("ix_market_daily_quotes_trade_date"), table_name="market_daily_quotes")
    op.drop_index(op.f("ix_market_daily_quotes_symbol"), table_name="market_daily_quotes")
    op.drop_index(op.f("ix_market_daily_quotes_sector"), table_name="market_daily_quotes")
    op.drop_index(op.f("ix_market_daily_quotes_industry"), table_name="market_daily_quotes")
    op.drop_index(op.f("ix_market_daily_quotes_concept"), table_name="market_daily_quotes")
    op.drop_index(op.f("ix_market_daily_quotes_asset_type"), table_name="market_daily_quotes")
    op.drop_table("market_daily_quotes")
    op.drop_index(op.f("ix_market_data_job_items_symbol"), table_name="market_data_job_items")
    op.drop_index(op.f("ix_market_data_job_items_status"), table_name="market_data_job_items")
    op.drop_index(op.f("ix_market_data_job_items_job_id"), table_name="market_data_job_items")
    op.drop_table("market_data_job_items")
    op.drop_index(op.f("ix_market_data_jobs_status"), table_name="market_data_jobs")
    op.drop_index(op.f("ix_market_data_jobs_job_type"), table_name="market_data_jobs")
    op.drop_index(op.f("ix_market_data_jobs_job_id"), table_name="market_data_jobs")
    op.drop_table("market_data_jobs")
