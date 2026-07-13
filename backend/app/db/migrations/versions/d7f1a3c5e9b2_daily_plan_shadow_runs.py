"""daily plan shadow comparison runs

Revision ID: d7f1a3c5e9b2
Revises: c4e8f2a6b9d1
Create Date: 2026-07-12 10:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "d7f1a3c5e9b2"
down_revision: str | None = "c4e8f2a6b9d1"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _json_type() -> sa.types.TypeEngine:
    return postgresql.JSONB().with_variant(sa.JSON(), "sqlite")


def upgrade() -> None:
    op.create_table(
        "daily_plan_shadow_runs",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("shadow_run_id", sa.String(length=64), nullable=False),
        sa.Column("daily_plan_run_id", sa.String(length=64), nullable=False),
        sa.Column("signal_date", sa.Date(), nullable=False),
        sa.Column("baseline_combo_key", sa.String(length=128), nullable=False),
        sa.Column("baseline_combo_version", sa.String(length=32), nullable=False),
        sa.Column("challenger_combo_key", sa.String(length=128), nullable=False),
        sa.Column("challenger_combo_version", sa.String(length=32), nullable=False),
        sa.Column("execution_spec_version", sa.String(length=64), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("baseline_count", sa.Integer(), nullable=False),
        sa.Column("challenger_count", sa.Integer(), nullable=False),
        sa.Column("added_count", sa.Integer(), nullable=False),
        sa.Column("removed_count", sa.Integer(), nullable=False),
        sa.Column("unchanged_count", sa.Integer(), nullable=False),
        sa.Column("ledger_json", _json_type(), nullable=False),
        sa.Column("summary_json", _json_type(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("shadow_run_id"),
        sa.UniqueConstraint(
            "daily_plan_run_id",
            "challenger_combo_key",
            name="uq_daily_plan_shadow_runs_plan_challenger",
        ),
    )
    for column in (
        "shadow_run_id",
        "daily_plan_run_id",
        "signal_date",
        "baseline_combo_key",
        "challenger_combo_key",
        "status",
    ):
        op.create_index(f"ix_daily_plan_shadow_runs_{column}", "daily_plan_shadow_runs", [column])


def downgrade() -> None:
    for column in (
        "status",
        "challenger_combo_key",
        "baseline_combo_key",
        "signal_date",
        "daily_plan_run_id",
        "shadow_run_id",
    ):
        op.drop_index(f"ix_daily_plan_shadow_runs_{column}", table_name="daily_plan_shadow_runs")
    op.drop_table("daily_plan_shadow_runs")
