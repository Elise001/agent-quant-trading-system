"""add market data backfill events

Revision ID: 1c3e5f7a9b20
Revises: 0b2c4d6e8f10
Create Date: 2026-06-21
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "1c3e5f7a9b20"
down_revision: str | None = "0b2c4d6e8f10"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _jsonb():
    return postgresql.JSONB().with_variant(sa.JSON(), "sqlite")


def upgrade() -> None:
    op.create_table(
        "market_data_backfill_events",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("event_id", sa.String(length=64), nullable=False),
        sa.Column("source", sa.String(length=64), nullable=False),
        sa.Column("task_type", sa.String(length=64), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("window_start", sa.Date(), nullable=True),
        sa.Column("window_end", sa.Date(), nullable=True),
        sa.Column("target_dates_json", _jsonb(), nullable=False),
        sa.Column("batch_limit", sa.Integer(), nullable=False),
        sa.Column("requested", sa.Integer(), nullable=False),
        sa.Column("completed", sa.Integer(), nullable=False),
        sa.Column("failed", sa.Integer(), nullable=False),
        sa.Column("inserted", sa.Integer(), nullable=False),
        sa.Column("updated", sa.Integer(), nullable=False),
        sa.Column("coverage_before", sa.Float(), nullable=True),
        sa.Column("coverage_after", sa.Float(), nullable=True),
        sa.Column("duration_ms", sa.Integer(), nullable=True),
        sa.Column("lesson_note", sa.Text(), nullable=True),
        sa.Column("stats_json", _jsonb(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    for column in (
        "event_id",
        "source",
        "task_type",
        "status",
        "window_start",
        "window_end",
    ):
        op.create_index(f"ix_market_data_backfill_events_{column}", "market_data_backfill_events", [column], unique=column == "event_id")


def downgrade() -> None:
    for column in (
        "window_end",
        "window_start",
        "status",
        "task_type",
        "source",
        "event_id",
    ):
        op.drop_index(f"ix_market_data_backfill_events_{column}", table_name="market_data_backfill_events")
    op.drop_table("market_data_backfill_events")
