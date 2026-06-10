"""add_analysis_batches

Revision ID: 6f0b5c2d9a1e
Revises: 9053727fce8e
Create Date: 2026-05-27 00:00:00.000000
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "6f0b5c2d9a1e"
down_revision = "9053727fce8e"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "analysis_batches",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("batch_id", sa.String(length=64), nullable=False),
        sa.Column("source", sa.String(length=64), nullable=True),
        sa.Column("timeframe", sa.String(length=16), nullable=False),
        sa.Column("trade_date", sa.Date(), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("total_count", sa.Integer(), nullable=False),
        sa.Column("success_count", sa.Integer(), nullable=False),
        sa.Column("failed_count", sa.Integer(), nullable=False),
        sa.Column("started_at", sa.DateTime(), nullable=True),
        sa.Column("finished_at", sa.DateTime(), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("context_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_analysis_batches_batch_id"), "analysis_batches", ["batch_id"], unique=True)
    op.create_index(op.f("ix_analysis_batches_trade_date"), "analysis_batches", ["trade_date"], unique=False)

    op.create_table(
        "analysis_batch_items",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("batch_id", sa.String(length=64), nullable=False),
        sa.Column("item_index", sa.Integer(), nullable=False),
        sa.Column("symbol", sa.String(length=32), nullable=False),
        sa.Column("asset_type", sa.String(length=32), nullable=False),
        sa.Column("timeframe", sa.String(length=16), nullable=False),
        sa.Column("trade_date", sa.Date(), nullable=False),
        sa.Column("run_id", sa.String(length=64), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("started_at", sa.DateTime(), nullable=True),
        sa.Column("finished_at", sa.DateTime(), nullable=True),
        sa.Column("context_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["batch_id"], ["analysis_batches.batch_id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("batch_id", "run_id", name="uq_analysis_batch_items_batch_run"),
    )
    op.create_index(op.f("ix_analysis_batch_items_batch_id"), "analysis_batch_items", ["batch_id"], unique=False)
    op.create_index(op.f("ix_analysis_batch_items_run_id"), "analysis_batch_items", ["run_id"], unique=True)
    op.create_index(op.f("ix_analysis_batch_items_symbol"), "analysis_batch_items", ["symbol"], unique=False)
    op.create_index(op.f("ix_analysis_batch_items_trade_date"), "analysis_batch_items", ["trade_date"], unique=False)


def downgrade() -> None:
    op.drop_index(op.f("ix_analysis_batch_items_trade_date"), table_name="analysis_batch_items")
    op.drop_index(op.f("ix_analysis_batch_items_symbol"), table_name="analysis_batch_items")
    op.drop_index(op.f("ix_analysis_batch_items_run_id"), table_name="analysis_batch_items")
    op.drop_index(op.f("ix_analysis_batch_items_batch_id"), table_name="analysis_batch_items")
    op.drop_table("analysis_batch_items")
    op.drop_index(op.f("ix_analysis_batches_trade_date"), table_name="analysis_batches")
    op.drop_index(op.f("ix_analysis_batches_batch_id"), table_name="analysis_batches")
    op.drop_table("analysis_batches")
