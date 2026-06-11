"""token scheduler and candidate lifecycle

Revision ID: 6d8e1f3a9b20
Revises: 5c7d9e1f2a30
Create Date: 2026-06-11 18:00:00.000000
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "6d8e1f3a9b20"
down_revision = "5c7d9e1f2a30"
branch_labels = None
depends_on = None


def upgrade() -> None:
    for name in ("avg_return_10d", "avg_return_20d", "median_return", "big_win_rate", "big_loss_rate"):
        op.add_column("wyckoff_signal_health_daily", sa.Column(name, sa.Float(), nullable=True))
    for name in ("return_10d", "return_20d", "mfe_pct", "mae_pct"):
        op.add_column("recommendation_performance", sa.Column(name, sa.Float(), nullable=True))
    op.add_column("data_source_quota_usage", sa.Column("token_slot", sa.String(length=32), nullable=True))
    op.add_column("data_source_quota_usage", sa.Column("attempt_no", sa.Integer(), server_default="1", nullable=False))
    op.create_index(op.f("ix_data_source_quota_usage_token_slot"), "data_source_quota_usage", ["token_slot"])

    op.create_table(
        "data_source_token_states",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("source", sa.String(length=64), nullable=False),
        sa.Column("token_slot", sa.String(length=32), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("daily_limit", sa.Integer(), nullable=True),
        sa.Column("daily_used", sa.Integer(), nullable=False),
        sa.Column("daily_window_date", sa.Date(), nullable=True),
        sa.Column("minute_used", sa.Integer(), nullable=False),
        sa.Column("minute_window_started_at", sa.DateTime(), nullable=True),
        sa.Column("cooldown_until", sa.DateTime(), nullable=True),
        sa.Column("consecutive_failures", sa.Integer(), nullable=False),
        sa.Column("last_success_at", sa.DateTime(), nullable=True),
        sa.Column("last_failed_at", sa.DateTime(), nullable=True),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("selection_count", sa.Integer(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("source", "token_slot", name="uq_data_source_token_state_slot"),
    )
    op.create_index(op.f("ix_data_source_token_states_source"), "data_source_token_states", ["source"])
    op.create_index(op.f("ix_data_source_token_states_token_slot"), "data_source_token_states", ["token_slot"])
    op.create_index(op.f("ix_data_source_token_states_status"), "data_source_token_states", ["status"])

    op.create_table(
        "candidate_lifecycles",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("trade_date", sa.Date(), nullable=False),
        sa.Column("symbol", sa.String(length=32), nullable=False),
        sa.Column("asset_type", sa.String(length=32), nullable=False),
        sa.Column("source_run_id", sa.String(length=64), nullable=True),
        sa.Column("candidate_tier", sa.String(length=32), nullable=False),
        sa.Column("strategy_track", sa.String(length=32), nullable=True),
        sa.Column("funnel_layer_reached", sa.String(length=16), nullable=True),
        sa.Column("lifecycle_status", sa.String(length=32), nullable=False),
        sa.Column("latest_phase", sa.String(length=32), nullable=True),
        sa.Column("trigger_price", sa.Float(), nullable=True),
        sa.Column("cancel_price", sa.Float(), nullable=True),
        sa.Column("risk_reward_ratio", sa.Float(), nullable=True),
        sa.Column("policy_version", sa.String(length=64), nullable=True),
        sa.Column("shadow_diff_type", sa.String(length=32), nullable=True),
        sa.Column("confirmed_at", sa.DateTime(), nullable=True),
        sa.Column("invalidated_at", sa.DateTime(), nullable=True),
        sa.Column("expired_at", sa.DateTime(), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(), nullable=True),
        sa.Column("evidence_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("phase_history_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("trade_date", "symbol", name="uq_candidate_lifecycle_trade_symbol"),
    )
    lifecycle_indexes = (
        "trade_date",
        "symbol",
        "source_run_id",
        "candidate_tier",
        "strategy_track",
        "lifecycle_status",
        "latest_phase",
    )
    for column in lifecycle_indexes:
        op.create_index(op.f(f"ix_candidate_lifecycles_{column}"), "candidate_lifecycles", [column])


def downgrade() -> None:
    lifecycle_indexes = (
        "latest_phase",
        "lifecycle_status",
        "strategy_track",
        "candidate_tier",
        "source_run_id",
        "symbol",
        "trade_date",
    )
    for column in lifecycle_indexes:
        op.drop_index(op.f(f"ix_candidate_lifecycles_{column}"), table_name="candidate_lifecycles")
    op.drop_table("candidate_lifecycles")
    op.drop_index(op.f("ix_data_source_token_states_status"), table_name="data_source_token_states")
    op.drop_index(op.f("ix_data_source_token_states_token_slot"), table_name="data_source_token_states")
    op.drop_index(op.f("ix_data_source_token_states_source"), table_name="data_source_token_states")
    op.drop_table("data_source_token_states")
    op.drop_index(op.f("ix_data_source_quota_usage_token_slot"), table_name="data_source_quota_usage")
    op.drop_column("data_source_quota_usage", "attempt_no")
    op.drop_column("data_source_quota_usage", "token_slot")
    for name in reversed(("return_10d", "return_20d", "mfe_pct", "mae_pct")):
        op.drop_column("recommendation_performance", name)
    for name in reversed(("avg_return_10d", "avg_return_20d", "median_return", "big_win_rate", "big_loss_rate")):
        op.drop_column("wyckoff_signal_health_daily", name)
