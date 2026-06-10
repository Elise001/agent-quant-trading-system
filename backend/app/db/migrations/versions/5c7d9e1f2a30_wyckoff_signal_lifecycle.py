"""wyckoff signal lifecycle

Revision ID: 5c7d9e1f2a30
Revises: 4b6c8d2e9f10
Create Date: 2026-06-11 12:00:00.000000
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "5c7d9e1f2a30"
down_revision = "4b6c8d2e9f10"
branch_labels = None
depends_on = None


def _jsonb() -> postgresql.JSONB:
    return postgresql.JSONB(astext_type=sa.Text())


def upgrade() -> None:
    op.create_table(
        "wyckoff_funnel_runs",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("run_id", sa.String(64), nullable=False),
        sa.Column("trade_date", sa.Date(), nullable=False),
        sa.Column("source_module", sa.String(64), nullable=False),
        sa.Column("market_regime", sa.String(32), nullable=False),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("universe_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("candidate_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("selected_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("input_summary_json", _jsonb(), nullable=False),
        sa.Column("output_summary_json", _jsonb(), nullable=False),
        sa.Column("started_at", sa.DateTime(), nullable=True),
        sa.Column("finished_at", sa.DateTime(), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_wyckoff_funnel_runs_run_id", "wyckoff_funnel_runs", ["run_id"], unique=True)
    op.create_index("ix_wyckoff_funnel_runs_trade_date", "wyckoff_funnel_runs", ["trade_date"])
    op.create_index("ix_wyckoff_funnel_runs_source_module", "wyckoff_funnel_runs", ["source_module"])
    op.create_index("ix_wyckoff_funnel_runs_market_regime", "wyckoff_funnel_runs", ["market_regime"])
    op.create_index("ix_wyckoff_funnel_runs_status", "wyckoff_funnel_runs", ["status"])

    op.create_table(
        "wyckoff_signal_events",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("source_run_id", sa.String(64), nullable=False),
        sa.Column("funnel_run_id", sa.String(64), nullable=True),
        sa.Column("source_module", sa.String(64), nullable=False),
        sa.Column("source_phase", sa.String(64), nullable=True),
        sa.Column("symbol", sa.String(32), nullable=False),
        sa.Column("asset_type", sa.String(32), nullable=False),
        sa.Column("signal_date", sa.Date(), nullable=False),
        sa.Column("signal_type", sa.String(32), nullable=False),
        sa.Column("channel", sa.String(32), nullable=False),
        sa.Column("thesis_bucket", sa.String(32), nullable=False),
        sa.Column("market_regime", sa.String(32), nullable=False),
        sa.Column("status", sa.String(32), nullable=False, server_default="PENDING"),
        sa.Column("signal_score", sa.Float(), nullable=False),
        sa.Column("structure_score", sa.Float(), nullable=False),
        sa.Column("reference_price", sa.Float(), nullable=True),
        sa.Column("stop_loss_price", sa.Float(), nullable=True),
        sa.Column("confirmed_at", sa.DateTime(), nullable=True),
        sa.Column("expired_at", sa.DateTime(), nullable=True),
        sa.Column("evidence_json", _jsonb(), nullable=False),
        sa.Column("outcome_json", _jsonb(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint(
            "source_run_id",
            "symbol",
            "signal_type",
            "signal_date",
            name="uq_wyckoff_signal_event_source_symbol_signal_date",
        ),
    )
    for column in (
        "source_run_id",
        "funnel_run_id",
        "source_module",
        "source_phase",
        "symbol",
        "signal_date",
        "signal_type",
        "channel",
        "thesis_bucket",
        "market_regime",
        "status",
    ):
        op.create_index(f"ix_wyckoff_signal_events_{column}", "wyckoff_signal_events", [column])

    op.create_table(
        "wyckoff_signal_health_daily",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("trade_date", sa.Date(), nullable=False),
        sa.Column("signal_type", sa.String(32), nullable=False),
        sa.Column("channel", sa.String(32), nullable=False),
        sa.Column("market_regime", sa.String(32), nullable=False),
        sa.Column("sample_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("confirmed_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("failed_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("hit_rate", sa.Float(), nullable=True),
        sa.Column("avg_return_1d", sa.Float(), nullable=True),
        sa.Column("avg_return_3d", sa.Float(), nullable=True),
        sa.Column("avg_return_5d", sa.Float(), nullable=True),
        sa.Column("avg_mfe", sa.Float(), nullable=True),
        sa.Column("avg_mae", sa.Float(), nullable=True),
        sa.Column("metrics_json", _jsonb(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint(
            "trade_date",
            "signal_type",
            "channel",
            "market_regime",
            name="uq_wyckoff_signal_health_dimensions",
        ),
    )
    for column in ("trade_date", "signal_type", "channel", "market_regime"):
        op.create_index(f"ix_wyckoff_signal_health_daily_{column}", "wyckoff_signal_health_daily", [column])

    op.create_table(
        "wyckoff_signal_policy_shadow_runs",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("run_id", sa.String(64), nullable=False),
        sa.Column("trade_date", sa.Date(), nullable=False),
        sa.Column("source_run_id", sa.String(64), nullable=True),
        sa.Column("static_selection_json", _jsonb(), nullable=False),
        sa.Column("dynamic_selection_json", _jsonb(), nullable=False),
        sa.Column("added_symbols_json", _jsonb(), nullable=False),
        sa.Column("removed_symbols_json", _jsonb(), nullable=False),
        sa.Column("metrics_json", _jsonb(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )
    op.create_index(
        "ix_wyckoff_signal_policy_shadow_runs_run_id", "wyckoff_signal_policy_shadow_runs", ["run_id"], unique=True
    )
    op.create_index(
        "ix_wyckoff_signal_policy_shadow_runs_trade_date", "wyckoff_signal_policy_shadow_runs", ["trade_date"]
    )
    op.create_index(
        "ix_wyckoff_signal_policy_shadow_runs_source_run_id", "wyckoff_signal_policy_shadow_runs", ["source_run_id"]
    )


def downgrade() -> None:
    op.drop_table("wyckoff_signal_policy_shadow_runs")
    op.drop_table("wyckoff_signal_health_daily")
    op.drop_table("wyckoff_signal_events")
    op.drop_table("wyckoff_funnel_runs")
