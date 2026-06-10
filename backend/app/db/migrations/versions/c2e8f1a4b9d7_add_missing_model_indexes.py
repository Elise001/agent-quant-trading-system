"""add missing model indexes

Revision ID: c2e8f1a4b9d7
Revises: a7f3d9c2e6b1
Create Date: 2026-06-03 00:00:00.000000
"""

from typing import Sequence, Union

from alembic import op


revision: str = "c2e8f1a4b9d7"
down_revision: Union[str, None] = "a7f3d9c2e6b1"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_index("ix_candidate_rule_changes_source", "candidate_rule_changes", ["source"], unique=False)
    op.create_index("ix_event_sector_impacts_event_id", "event_sector_impacts", ["event_id"], unique=False)
    op.create_index("ix_event_sector_impacts_sector", "event_sector_impacts", ["sector"], unique=False)
    op.create_index("ix_event_sources_source_name", "event_sources", ["source_name"], unique=False)
    op.create_index("ix_event_symbol_impacts_event_id", "event_symbol_impacts", ["event_id"], unique=False)
    op.create_index("ix_event_symbol_impacts_sector", "event_symbol_impacts", ["sector"], unique=False)
    op.create_index("ix_event_symbol_impacts_symbol", "event_symbol_impacts", ["symbol"], unique=False)
    op.create_index("ix_market_events_event_type", "market_events", ["event_type"], unique=False)
    op.create_index("ix_market_events_source_id", "market_events", ["source_id"], unique=False)
    op.create_index("ix_ml_samples_symbol", "ml_samples", ["symbol"], unique=False)
    op.create_index("ix_ml_samples_trade_date", "ml_samples", ["trade_date"], unique=False)
    op.create_index("ix_offline_backtest_runs_candidate_rule_id", "offline_backtest_runs", ["candidate_rule_id"], unique=False)
    op.create_index("ix_offline_backtest_runs_status", "offline_backtest_runs", ["status"], unique=False)
    op.create_index("ix_recommendation_performance_symbol", "recommendation_performance", ["symbol"], unique=False)
    op.create_index("ix_report_records_report_type", "report_records", ["report_type"], unique=False)
    op.create_index("ix_report_records_symbol", "report_records", ["symbol"], unique=False)
    op.create_index("ix_trading_session_runs_session_phase", "trading_session_runs", ["session_phase"], unique=False)
    op.create_index("ix_trading_session_runs_status", "trading_session_runs", ["status"], unique=False)
    op.create_index("ix_trading_session_runs_trade_date", "trading_session_runs", ["trade_date"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_trading_session_runs_trade_date", table_name="trading_session_runs")
    op.drop_index("ix_trading_session_runs_status", table_name="trading_session_runs")
    op.drop_index("ix_trading_session_runs_session_phase", table_name="trading_session_runs")
    op.drop_index("ix_report_records_symbol", table_name="report_records")
    op.drop_index("ix_report_records_report_type", table_name="report_records")
    op.drop_index("ix_recommendation_performance_symbol", table_name="recommendation_performance")
    op.drop_index("ix_offline_backtest_runs_status", table_name="offline_backtest_runs")
    op.drop_index("ix_offline_backtest_runs_candidate_rule_id", table_name="offline_backtest_runs")
    op.drop_index("ix_ml_samples_trade_date", table_name="ml_samples")
    op.drop_index("ix_ml_samples_symbol", table_name="ml_samples")
    op.drop_index("ix_market_events_source_id", table_name="market_events")
    op.drop_index("ix_market_events_event_type", table_name="market_events")
    op.drop_index("ix_event_symbol_impacts_symbol", table_name="event_symbol_impacts")
    op.drop_index("ix_event_symbol_impacts_sector", table_name="event_symbol_impacts")
    op.drop_index("ix_event_symbol_impacts_event_id", table_name="event_symbol_impacts")
    op.drop_index("ix_event_sources_source_name", table_name="event_sources")
    op.drop_index("ix_event_sector_impacts_sector", table_name="event_sector_impacts")
    op.drop_index("ix_event_sector_impacts_event_id", table_name="event_sector_impacts")
    op.drop_index("ix_candidate_rule_changes_source", table_name="candidate_rule_changes")
