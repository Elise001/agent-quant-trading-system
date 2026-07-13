"""add theme refresh run audit

Revision ID: e8a2c4f6b1d3
Revises: d7f1a3c5e9b2
Create Date: 2026-07-12 09:30:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "e8a2c4f6b1d3"
down_revision: str | None = "d7f1a3c5e9b2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _json_type() -> sa.types.TypeEngine:
    return postgresql.JSONB().with_variant(sa.JSON(), "sqlite")


def upgrade() -> None:
    op.create_table(
        "theme_refresh_runs",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("run_id", sa.String(length=64), nullable=False),
        sa.Column("started_at", sa.DateTime(), nullable=False),
        sa.Column("completed_at", sa.DateTime(), nullable=True),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("themes_checked", sa.Integer(), nullable=False),
        sa.Column("created_count", sa.Integer(), nullable=False),
        sa.Column("skipped_count", sa.Integer(), nullable=False),
        sa.Column("rejected_count", sa.Integer(), nullable=False),
        sa.Column("failed_count", sa.Integer(), nullable=False),
        sa.Column("source_results_json", _json_type(), nullable=False),
        sa.Column("quality_repair_json", _json_type(), nullable=False),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_theme_refresh_runs_run_id", "theme_refresh_runs", ["run_id"], unique=True)
    for column in ("started_at", "completed_at", "status"):
        op.create_index(f"ix_theme_refresh_runs_{column}", "theme_refresh_runs", [column])


def downgrade() -> None:
    for index in (
        "ix_theme_refresh_runs_status",
        "ix_theme_refresh_runs_completed_at",
        "ix_theme_refresh_runs_started_at",
        "ix_theme_refresh_runs_run_id",
    ):
        op.drop_index(index, table_name="theme_refresh_runs")
    op.drop_table("theme_refresh_runs")
