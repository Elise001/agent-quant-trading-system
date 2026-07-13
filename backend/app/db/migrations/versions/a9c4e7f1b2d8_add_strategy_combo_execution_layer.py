"""add strategy combo execution layer

Revision ID: a9c4e7f1b2d8
Revises: 3a5c7e9d1f24
Create Date: 2026-07-07 21:30:00
"""

from datetime import date, datetime

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "a9c4e7f1b2d8"
down_revision = "3a5c7e9d1f24"
branch_labels = None
depends_on = None


def _json_type() -> sa.types.TypeEngine:
    return postgresql.JSONB().with_variant(sa.JSON(), "sqlite")


def upgrade() -> None:
    created_at = datetime(2026, 7, 7, 21, 30, 0)
    op.create_table(
        "strategy_combos",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("combo_key", sa.String(length=128), nullable=False),
        sa.Column("version", sa.String(length=32), nullable=False),
        sa.Column("name", sa.String(length=128), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("metrics_json", _json_type(), nullable=False),
        sa.Column("gate_json", _json_type(), nullable=False),
        sa.Column("policy_json", _json_type(), nullable=False),
        sa.Column("effective_from", sa.Date(), nullable=True),
        sa.Column("retired_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("combo_key", "version", name="uq_strategy_combos_key_version"),
    )
    op.create_index("ix_strategy_combos_combo_key", "strategy_combos", ["combo_key"], unique=False)
    op.create_index("ix_strategy_combos_status", "strategy_combos", ["status"], unique=False)
    op.create_index(
        "uq_strategy_combos_current_key",
        "strategy_combos",
        ["combo_key"],
        unique=True,
        postgresql_where=sa.text("retired_at IS NULL"),
    )
    op.create_table(
        "strategy_combo_components",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("combo_key", sa.String(length=128), nullable=False),
        sa.Column("combo_version", sa.String(length=32), nullable=False),
        sa.Column("component_strategy_key", sa.String(length=64), nullable=False),
        sa.Column("component_name", sa.String(length=128), nullable=False),
        sa.Column("role", sa.String(length=64), nullable=False),
        sa.Column("route_regimes_json", _json_type(), nullable=False),
        sa.Column("candidate_layer", sa.String(length=32), nullable=False),
        sa.Column("slot_limit", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "combo_key",
            "combo_version",
            "component_strategy_key",
            name="uq_strategy_combo_components_identity",
        ),
    )
    op.create_index(
        "ix_strategy_combo_components_combo_key",
        "strategy_combo_components",
        ["combo_key"],
        unique=False,
    )
    op.create_index(
        "ix_strategy_combo_components_combo_version",
        "strategy_combo_components",
        ["combo_version"],
        unique=False,
    )
    op.create_index(
        "ix_strategy_combo_components_component_strategy_key",
        "strategy_combo_components",
        ["component_strategy_key"],
        unique=False,
    )
    op.create_index(
        "ix_strategy_combo_components_candidate_layer",
        "strategy_combo_components",
        ["candidate_layer"],
        unique=False,
    )
    op.create_index("ix_strategy_combo_components_role", "strategy_combo_components", ["role"], unique=False)
    op.create_index("ix_strategy_combo_components_status", "strategy_combo_components", ["status"], unique=False)
    op.create_table(
        "daily_plan_combo_runs",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("daily_plan_run_id", sa.String(length=64), nullable=False),
        sa.Column("combo_key", sa.String(length=128), nullable=False),
        sa.Column("combo_version", sa.String(length=32), nullable=False),
        sa.Column("signal_date", sa.Date(), nullable=False),
        sa.Column("route_regime", sa.String(length=32), nullable=True),
        sa.Column("market_regime", sa.String(length=32), nullable=True),
        sa.Column("formal_limit", sa.Integer(), nullable=False),
        sa.Column("observation_limit", sa.Integer(), nullable=False),
        sa.Column("formal_count", sa.Integer(), nullable=False),
        sa.Column("observation_count", sa.Integer(), nullable=False),
        sa.Column("decision_json", _json_type(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("daily_plan_run_id", name="uq_daily_plan_combo_runs_plan_run"),
    )
    op.create_index(
        "ix_daily_plan_combo_runs_daily_plan_run_id",
        "daily_plan_combo_runs",
        ["daily_plan_run_id"],
        unique=False,
    )
    op.create_index("ix_daily_plan_combo_runs_combo_key", "daily_plan_combo_runs", ["combo_key"], unique=False)
    op.create_index("ix_daily_plan_combo_runs_signal_date", "daily_plan_combo_runs", ["signal_date"], unique=False)
    op.create_index("ix_daily_plan_combo_runs_route_regime", "daily_plan_combo_runs", ["route_regime"], unique=False)
    op.create_index("ix_daily_plan_combo_runs_market_regime", "daily_plan_combo_runs", ["market_regime"], unique=False)

    op.add_column("trade_theses", sa.Column("candidate_layer", sa.String(length=32), nullable=True))
    op.add_column("trade_theses", sa.Column("execution_combo_key", sa.String(length=128), nullable=True))
    op.add_column("trade_theses", sa.Column("execution_combo_version", sa.String(length=32), nullable=True))
    op.add_column("trade_theses", sa.Column("component_strategy_key", sa.String(length=64), nullable=True))
    op.add_column("trade_theses", sa.Column("component_role", sa.String(length=64), nullable=True))
    op.add_column("trade_theses", sa.Column("selection_policy", sa.String(length=64), nullable=True))
    op.add_column("trade_theses", sa.Column("selection_rank", sa.Integer(), nullable=True))
    op.create_index("ix_trade_theses_candidate_layer", "trade_theses", ["candidate_layer"], unique=False)
    op.create_index("ix_trade_theses_execution_combo_key", "trade_theses", ["execution_combo_key"], unique=False)
    op.create_index(
        "ix_trade_theses_execution_combo_version",
        "trade_theses",
        ["execution_combo_version"],
        unique=False,
    )
    op.create_index("ix_trade_theses_component_strategy_key", "trade_theses", ["component_strategy_key"], unique=False)
    op.create_index("ix_trade_theses_component_role", "trade_theses", ["component_role"], unique=False)
    op.create_index("ix_trade_theses_selection_policy", "trade_theses", ["selection_policy"], unique=False)

    combo_key = "trend_ex_cyclical_combo_context_source_163_93_v1"
    combo_version = "163/93"
    op.bulk_insert(
        sa.table(
            "strategy_combos",
            sa.column("combo_key", sa.String),
            sa.column("version", sa.String),
            sa.column("name", sa.String),
            sa.column("status", sa.String),
            sa.column("metrics_json", _json_type()),
            sa.column("gate_json", _json_type()),
            sa.column("policy_json", _json_type()),
            sa.column("effective_from", sa.Date),
            sa.column("retired_at", sa.DateTime),
            sa.column("created_at", sa.DateTime),
        ),
        [
            {
                "combo_key": combo_key,
                "version": combo_version,
                "name": "当前主策略组合",
                "status": "SHADOW",
                "metrics_json": {
                    "average_return_pct": 7.5262,
                    "win_rate_pct": 65.6442,
                    "sample_count": 163,
                    "signal_date_count": 93,
                },
                "gate_json": {
                    "production_ready": False,
                    "safe_to_trade": False,
                    "formal_forward_ready": False,
                },
                "policy_json": {
                    "formal_limit": 3,
                    "observation_limit": 2,
                    "risk_off_formal_count": 0,
                },
                "effective_from": date(2026, 6, 30),
                "retired_at": None,
                "created_at": created_at,
            }
        ],
    )
    op.bulk_insert(
        sa.table(
            "strategy_combo_components",
            sa.column("combo_key", sa.String),
            sa.column("combo_version", sa.String),
            sa.column("component_strategy_key", sa.String),
            sa.column("component_name", sa.String),
            sa.column("role", sa.String),
            sa.column("route_regimes_json", _json_type()),
            sa.column("candidate_layer", sa.String),
            sa.column("slot_limit", sa.Integer),
            sa.column("status", sa.String),
            sa.column("created_at", sa.DateTime),
        ),
        [
            {
                "combo_key": combo_key,
                "combo_version": combo_version,
                "component_strategy_key": "TREND_PULLBACK",
                "component_name": "过热期趋势低波精选",
                "role": "TREND",
                "route_regimes_json": ["HOT"],
                "candidate_layer": "FORMAL",
                "slot_limit": 3,
                "status": "ACTIVE",
                "created_at": created_at,
            },
            {
                "combo_key": combo_key,
                "combo_version": combo_version,
                "component_strategy_key": "WEAK_SUPPORT_RECLAIM",
                "component_name": "弱市支撑收回精选",
                "role": "WEAK_REPAIR",
                "route_regimes_json": ["WEAK"],
                "candidate_layer": "FORMAL",
                "slot_limit": 3,
                "status": "ACTIVE",
                "created_at": created_at,
            },
            {
                "combo_key": combo_key,
                "combo_version": combo_version,
                "component_strategy_key": "REPAIR_STRONG_LOWVOL_RECLAIM",
                "component_name": "修复路由强RS低波纸面观察",
                "role": "REPAIR_OBSERVATION",
                "route_regimes_json": ["REPAIR"],
                "candidate_layer": "OBSERVATION",
                "slot_limit": 2,
                "status": "SHADOW",
                "created_at": created_at,
            },
            {
                "combo_key": combo_key,
                "combo_version": combo_version,
                "component_strategy_key": "DEFENSIVE_REPLACEMENT",
                "component_name": "弱市低波防守替代",
                "role": "DEFENSIVE_OBSERVATION",
                "route_regimes_json": ["WEAK"],
                "candidate_layer": "OBSERVATION",
                "slot_limit": 2,
                "status": "SHADOW",
                "created_at": created_at,
            },
        ],
    )
    bind = op.get_bind()
    dialect = bind.dialect.name
    recommendation_tier_expr = (
        "json_extract(features_json, '$.recommendation_tier')"
        if dialect == "sqlite"
        else "features_json ->> 'recommendation_tier'"
    )
    bind.execute(
        sa.text(
        """
        UPDATE trade_theses
        SET candidate_layer = CASE
            WHEN {recommendation_tier_expr} = 'RESEARCH_TRIAL' THEN 'OBSERVATION'
            ELSE 'FORMAL_LEGACY'
        END,
        component_strategy_key = strategy_key,
        execution_combo_key = :combo_key,
        execution_combo_version = :combo_version
        WHERE candidate_layer IS NULL
        """.format(recommendation_tier_expr=recommendation_tier_expr)
        ),
        {"combo_key": combo_key, "combo_version": combo_version},
    )


def downgrade() -> None:
    op.drop_index("ix_trade_theses_selection_policy", table_name="trade_theses")
    op.drop_index("ix_trade_theses_component_role", table_name="trade_theses")
    op.drop_index("ix_trade_theses_component_strategy_key", table_name="trade_theses")
    op.drop_index("ix_trade_theses_execution_combo_version", table_name="trade_theses")
    op.drop_index("ix_trade_theses_execution_combo_key", table_name="trade_theses")
    op.drop_index("ix_trade_theses_candidate_layer", table_name="trade_theses")
    op.drop_column("trade_theses", "selection_rank")
    op.drop_column("trade_theses", "selection_policy")
    op.drop_column("trade_theses", "component_role")
    op.drop_column("trade_theses", "component_strategy_key")
    op.drop_column("trade_theses", "execution_combo_version")
    op.drop_column("trade_theses", "execution_combo_key")
    op.drop_column("trade_theses", "candidate_layer")
    op.drop_index("ix_daily_plan_combo_runs_market_regime", table_name="daily_plan_combo_runs")
    op.drop_index("ix_daily_plan_combo_runs_route_regime", table_name="daily_plan_combo_runs")
    op.drop_index("ix_daily_plan_combo_runs_signal_date", table_name="daily_plan_combo_runs")
    op.drop_index("ix_daily_plan_combo_runs_combo_key", table_name="daily_plan_combo_runs")
    op.drop_index("ix_daily_plan_combo_runs_daily_plan_run_id", table_name="daily_plan_combo_runs")
    op.drop_table("daily_plan_combo_runs")
    op.drop_index("ix_strategy_combo_components_status", table_name="strategy_combo_components")
    op.drop_index("ix_strategy_combo_components_role", table_name="strategy_combo_components")
    op.drop_index("ix_strategy_combo_components_candidate_layer", table_name="strategy_combo_components")
    op.drop_index("ix_strategy_combo_components_component_strategy_key", table_name="strategy_combo_components")
    op.drop_index("ix_strategy_combo_components_combo_version", table_name="strategy_combo_components")
    op.drop_index("ix_strategy_combo_components_combo_key", table_name="strategy_combo_components")
    op.drop_table("strategy_combo_components")
    op.drop_index("uq_strategy_combos_current_key", table_name="strategy_combos")
    op.drop_index("ix_strategy_combos_status", table_name="strategy_combos")
    op.drop_index("ix_strategy_combos_combo_key", table_name="strategy_combos")
    op.drop_table("strategy_combos")
