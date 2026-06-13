"""rebuild core trading system

Revision ID: a1b2c3d4e5f6
Revises: 8f1a3c5d7e90
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "a1b2c3d4e5f6"
down_revision = "8f1a3c5d7e90"
branch_labels = None
depends_on = None


OLD_DERIVED_TABLES = [
    "simulated_fills",
    "simulation_positions",
    "trade_plan_events",
    "trade_plans",
    "trading_session_runs",
    "offline_backtest_runs",
    "candidate_rule_changes",
    "ml_model_versions",
    "ml_samples",
    "post_market_reviews",
    "recommendation_performance",
    "report_records",
    "candidate_lifecycles",
    "wyckoff_signal_policy_shadow_runs",
    "wyckoff_signal_registry",
    "wyckoff_signal_health_daily",
    "wyckoff_signal_events",
    "wyckoff_funnel_runs",
    "leader_candidates",
    "scan_job_items",
    "scan_jobs",
    "analysis_batch_items",
    "analysis_batches",
    "simulation_signals",
    "decisions",
    "risk_arbitrations",
    "agent_results",
    "rule_results",
    "market_packets",
    "market_events",
    "event_symbol_impacts",
    "event_sector_impacts",
    "event_agent_artifacts",
    "event_raw_evidence",
    "event_fetch_source_items",
    "event_fetch_jobs",
    "event_sources",
    "sector_fund_flows",
    "sector_theme_mappings",
    "market_data_job_items",
    "market_data_jobs",
    "data_source_quota_usage",
    "task_runs",
    "market_daily_quotes",
]


def upgrade() -> None:
    for table in OLD_DERIVED_TABLES:
        op.execute(sa.text(f'DROP TABLE IF EXISTS "{table}" CASCADE'))

    op.create_table(
        "daily_bars",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("symbol", sa.String(32), nullable=False),
        sa.Column("trade_date", sa.Date(), nullable=False),
        sa.Column("open", sa.Float(), nullable=False),
        sa.Column("high", sa.Float(), nullable=False),
        sa.Column("low", sa.Float(), nullable=False),
        sa.Column("close", sa.Float(), nullable=False),
        sa.Column("pre_close", sa.Float()),
        sa.Column("volume", sa.Float(), nullable=False),
        sa.Column("amount", sa.Float()),
        sa.Column("turnover_rate", sa.Float()),
        sa.Column("adj_factor", sa.Float()),
        sa.Column("qfq_open", sa.Float()),
        sa.Column("qfq_high", sa.Float()),
        sa.Column("qfq_low", sa.Float()),
        sa.Column("qfq_close", sa.Float()),
        sa.Column("source", sa.String(64), nullable=False),
        sa.Column("quality_status", sa.String(32), nullable=False, server_default="VALID"),
        sa.Column("fetched_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("raw_json", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("symbol", "trade_date", name="uq_daily_bars_symbol_date"),
    )
    for column in ("symbol", "trade_date", "source", "quality_status"):
        op.create_index(f"ix_daily_bars_{column}", "daily_bars", [column])

    _create_json_entity(
        "quote_snapshots",
        [
            sa.Column("snapshot_id", sa.String(64), unique=True, nullable=False),
            sa.Column("symbol", sa.String(32), nullable=False),
            sa.Column("trade_date", sa.Date(), nullable=False),
            sa.Column("phase", sa.String(32), nullable=False),
            sa.Column("quote_time", sa.DateTime()),
            sa.Column("last_price", sa.Float(), nullable=False),
            sa.Column("open", sa.Float()),
            sa.Column("high", sa.Float()),
            sa.Column("low", sa.Float()),
            sa.Column("pre_close", sa.Float()),
            sa.Column("volume", sa.Float()),
            sa.Column("amount", sa.Float()),
            sa.Column("source", sa.String(64), nullable=False),
            sa.Column("raw_json", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        ],
    )
    _create_simple_tables()


def _base_columns():
    return [
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
    ]


def _create_json_entity(name: str, columns: list[sa.Column]) -> None:
    op.create_table(name, *_base_columns(), *columns)


def _create_simple_tables() -> None:
    j = postgresql.JSONB()
    _create_json_entity(
        "market_regimes",
        [
            sa.Column("trade_date", sa.Date(), unique=True, nullable=False),
            sa.Column("regime", sa.String(32), nullable=False),
            sa.Column("sentiment_phase", sa.String(32), nullable=False),
            sa.Column("breadth", sa.Float()),
            sa.Column("limit_up_count", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("limit_down_count", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("score", sa.Float(), nullable=False, server_default="50"),
            sa.Column("evidence_json", j, nullable=False, server_default=sa.text("'{}'::jsonb")),
        ],
    )
    _create_json_entity(
        "sector_states",
        [
            sa.Column("trade_date", sa.Date(), nullable=False),
            sa.Column("sector", sa.String(128), nullable=False),
            sa.Column("state", sa.String(32), nullable=False),
            sa.Column("strength", sa.Float(), nullable=False),
            sa.Column("persistence_days", sa.Integer(), nullable=False, server_default="1"),
            sa.Column("breadth", sa.Float()),
            sa.Column("evidence_json", j, nullable=False, server_default=sa.text("'{}'::jsonb")),
            sa.UniqueConstraint("trade_date", "sector", name="uq_sector_states_date_sector"),
        ],
    )
    _create_json_entity(
        "strategy_versions",
        [
            sa.Column("strategy_key", sa.String(64), nullable=False),
            sa.Column("version", sa.String(32), nullable=False),
            sa.Column("name", sa.String(128), nullable=False),
            sa.Column("status", sa.String(32), nullable=False),
            sa.Column("parameters_json", j, nullable=False, server_default=sa.text("'{}'::jsonb")),
            sa.Column("backtest_json", j, nullable=False, server_default=sa.text("'{}'::jsonb")),
            sa.Column("source_note", sa.Text(), nullable=False),
            sa.Column("effective_from", sa.Date()),
            sa.Column("retired_at", sa.DateTime()),
            sa.UniqueConstraint("strategy_key", "version", name="uq_strategy_versions_key_version"),
        ],
    )
    _create_json_entity(
        "daily_plan_runs",
        [
            sa.Column("run_id", sa.String(64), unique=True, nullable=False),
            sa.Column("trade_date", sa.Date(), unique=True, nullable=False),
            sa.Column("status", sa.String(32), nullable=False),
            sa.Column("completed_steps_json", j, nullable=False, server_default=sa.text("'[]'::jsonb")),
            sa.Column("summary_json", j, nullable=False, server_default=sa.text("'{}'::jsonb")),
            sa.Column("started_at", sa.DateTime()),
            sa.Column("finished_at", sa.DateTime()),
            sa.Column("error_message", sa.Text()),
        ],
    )
    _create_json_entity(
        "trade_theses",
        [
            sa.Column("thesis_id", sa.String(64), unique=True, nullable=False),
            sa.Column("symbol", sa.String(32), nullable=False),
            sa.Column("name", sa.String(128)),
            sa.Column("sector", sa.String(128)),
            sa.Column("origin", sa.String(32), nullable=False),
            sa.Column("strategy_key", sa.String(64), nullable=False),
            sa.Column("strategy_version", sa.String(32), nullable=False),
            sa.Column("signal_date", sa.Date(), nullable=False),
            sa.Column("status", sa.String(32), nullable=False),
            sa.Column("score", sa.Float(), nullable=False),
            sa.Column("reference_price", sa.Float(), nullable=False),
            sa.Column("entry_low", sa.Float(), nullable=False),
            sa.Column("entry_high", sa.Float(), nullable=False),
            sa.Column("stop_loss", sa.Float(), nullable=False),
            sa.Column("take_profit_1", sa.Float(), nullable=False),
            sa.Column("take_profit_2", sa.Float()),
            sa.Column("expected_return", sa.Float()),
            sa.Column("expected_drawdown", sa.Float()),
            sa.Column("historical_win_rate", sa.Float()),
            sa.Column("max_holding_days", sa.Integer(), nullable=False, server_default="20"),
            sa.Column("valid_until", sa.Date(), nullable=False),
            sa.Column("reasons_json", j, nullable=False, server_default=sa.text("'[]'::jsonb")),
            sa.Column("counter_evidence_json", j, nullable=False, server_default=sa.text("'[]'::jsonb")),
            sa.Column("features_json", j, nullable=False, server_default=sa.text("'{}'::jsonb")),
            sa.Column("confirmed_at", sa.DateTime()),
            sa.Column("closed_at", sa.DateTime()),
        ],
    )
    _create_json_entity(
        "recommendation_outcomes",
        [
            sa.Column("thesis_id", sa.String(64), unique=True, nullable=False),
            sa.Column("return_1d", sa.Float()),
            sa.Column("return_3d", sa.Float()),
            sa.Column("return_5d", sa.Float()),
            sa.Column("return_10d", sa.Float()),
            sa.Column("return_20d", sa.Float()),
            sa.Column("mfe_pct", sa.Float()),
            sa.Column("mae_pct", sa.Float()),
            sa.Column("first_hit", sa.String(32)),
            sa.Column("first_hit_date", sa.Date()),
            sa.Column("maturity_status", sa.String(32), nullable=False, server_default="PENDING"),
            sa.Column("details_json", j, nullable=False, server_default=sa.text("'{}'::jsonb")),
            sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        ],
    )
    _create_json_entity(
        "positions",
        [
            sa.Column("position_id", sa.String(64), unique=True, nullable=False),
            sa.Column("thesis_id", sa.String(64), unique=True, nullable=False),
            sa.Column("symbol", sa.String(32), nullable=False),
            sa.Column("name", sa.String(128)),
            sa.Column("sector", sa.String(128)),
            sa.Column("status", sa.String(32), nullable=False, server_default="OPEN"),
            sa.Column("opened_on", sa.Date(), nullable=False),
            sa.Column("closed_on", sa.Date()),
            sa.Column("quantity", sa.Integer(), nullable=False),
            sa.Column("available_quantity", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("average_cost", sa.Float(), nullable=False),
            sa.Column("position_pct", sa.Float(), nullable=False, server_default="10"),
            sa.Column("current_price", sa.Float()),
            sa.Column("stop_loss", sa.Float(), nullable=False),
            sa.Column("take_profit_1", sa.Float(), nullable=False),
            sa.Column("take_profit_2", sa.Float()),
            sa.Column("highest_price", sa.Float()),
            sa.Column("holding_days", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("latest_action", sa.String(32), nullable=False, server_default="HOLD"),
            sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        ],
    )
    _create_json_entity(
        "position_events",
        [
            sa.Column("event_id", sa.String(64), unique=True, nullable=False),
            sa.Column("position_id", sa.String(64), nullable=False),
            sa.Column("trade_date", sa.Date(), nullable=False),
            sa.Column("action", sa.String(32), nullable=False),
            sa.Column("price", sa.Float()),
            sa.Column("quantity", sa.Integer()),
            sa.Column("reason", sa.Text(), nullable=False),
            sa.Column("details_json", j, nullable=False, server_default=sa.text("'{}'::jsonb")),
        ],
    )
    _create_json_entity(
        "deep_analyses",
        [
            sa.Column("run_id", sa.String(64), unique=True, nullable=False),
            sa.Column("trade_date", sa.Date(), nullable=False),
            sa.Column("symbols_json", j, nullable=False),
            sa.Column("status", sa.String(32), nullable=False),
            sa.Column("local_analysis_json", j, nullable=False, server_default=sa.text("'{}'::jsonb")),
            sa.Column("strategy_audit_json", j, nullable=False, server_default=sa.text("'{}'::jsonb")),
            sa.Column("event_research_json", j, nullable=False, server_default=sa.text("'{}'::jsonb")),
            sa.Column("error_message", sa.Text()),
        ],
    )
    _create_json_entity(
        "model_versions",
        [
            sa.Column("model_id", sa.String(64), unique=True, nullable=False),
            sa.Column("status", sa.String(32), nullable=False),
            sa.Column("sample_count", sa.Integer(), nullable=False),
            sa.Column("metrics_json", j, nullable=False, server_default=sa.text("'{}'::jsonb")),
            sa.Column("artifact_path", sa.Text()),
            sa.Column("reviewed", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("published_at", sa.DateTime()),
        ],
    )


def downgrade() -> None:
    raise RuntimeError("This destructive migration is intentionally irreversible")
