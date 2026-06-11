from datetime import datetime

from sqlalchemy import Boolean, Date, DateTime, Float, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.time import beijing_now
from app.db.session import Base


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(DateTime, default=beijing_now, nullable=False)


class MarketPacketRecord(Base, TimestampMixin):
    __tablename__ = "market_packets"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    run_id: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    symbol: Mapped[str] = mapped_column(String(32), index=True, nullable=False)
    asset_type: Mapped[str] = mapped_column(String(32), nullable=False)
    timeframe: Mapped[str] = mapped_column(String(16), default="1d", nullable=False)
    trade_date: Mapped[datetime] = mapped_column(Date, index=True, nullable=False)
    quality_score: Mapped[float] = mapped_column(Float, nullable=False)
    data_freshness_json: Mapped[dict | None] = mapped_column(JSONB)
    packet_json: Mapped[dict] = mapped_column(JSONB, nullable=False)


class RuleResultRecord(Base, TimestampMixin):
    __tablename__ = "rule_results"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    run_id: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    symbol: Mapped[str] = mapped_column(String(32), index=True, nullable=False)
    asset_type: Mapped[str] = mapped_column(String(32), nullable=False)
    timeframe: Mapped[str] = mapped_column(String(16), default="1d", nullable=False)
    trade_date: Mapped[datetime] = mapped_column(Date, index=True, nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    score: Mapped[float] = mapped_column(Float, nullable=False)
    blocked: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    result_json: Mapped[dict] = mapped_column(JSONB, nullable=False)


class AgentResultRecord(Base, TimestampMixin):
    __tablename__ = "agent_results"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    run_id: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    symbol: Mapped[str] = mapped_column(String(32), index=True, nullable=False)
    asset_type: Mapped[str] = mapped_column(String(32), nullable=False)
    timeframe: Mapped[str] = mapped_column(String(16), default="1d", nullable=False)
    trade_date: Mapped[datetime] = mapped_column(Date, index=True, nullable=False)
    agent_name: Mapped[str] = mapped_column(String(80), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    model_provider: Mapped[str | None] = mapped_column(String(64))
    model_name: Mapped[str | None] = mapped_column(String(128))
    prompt_version: Mapped[str | None] = mapped_column(String(64))
    agent_version: Mapped[str | None] = mapped_column(String(64))
    input_json: Mapped[dict | None] = mapped_column(JSONB)
    result_json: Mapped[dict] = mapped_column(JSONB, nullable=False)


class RiskArbitrationRecord(Base, TimestampMixin):
    __tablename__ = "risk_arbitrations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    run_id: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    symbol: Mapped[str] = mapped_column(String(32), index=True, nullable=False)
    asset_type: Mapped[str] = mapped_column(String(32), nullable=False)
    timeframe: Mapped[str] = mapped_column(String(16), default="1d", nullable=False)
    trade_date: Mapped[datetime] = mapped_column(Date, index=True, nullable=False)
    risk_level: Mapped[str] = mapped_column(String(32), nullable=False)
    blocked: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    decision_permission_json: Mapped[list[str]] = mapped_column(JSONB, nullable=False)
    data_freshness_constraints_json: Mapped[list | None] = mapped_column(JSONB)
    result_json: Mapped[dict] = mapped_column(JSONB, nullable=False)


class DecisionRecord(Base, TimestampMixin):
    __tablename__ = "decisions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    run_id: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    symbol: Mapped[str] = mapped_column(String(32), index=True, nullable=False)
    asset_type: Mapped[str] = mapped_column(String(32), nullable=False)
    timeframe: Mapped[str] = mapped_column(String(16), default="1d", nullable=False)
    trade_date: Mapped[datetime] = mapped_column(Date, index=True, nullable=False)
    decision: Mapped[str] = mapped_column(String(32), nullable=False)
    confidence: Mapped[float] = mapped_column(Float, nullable=False)
    risk_level: Mapped[str] = mapped_column(String(32), nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    data_freshness_json: Mapped[dict | None] = mapped_column(JSONB)
    ml_signal_summary_json: Mapped[dict | None] = mapped_column(JSONB)
    decision_constraints_json: Mapped[list | None] = mapped_column(JSONB)
    result_json: Mapped[dict] = mapped_column(JSONB, nullable=False)
    archived_at: Mapped[datetime | None] = mapped_column(DateTime, index=True)
    archived_reason: Mapped[str | None] = mapped_column(Text)


class SimulationSignalRecord(Base, TimestampMixin):
    __tablename__ = "simulation_signals"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    run_id: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    source_run_id: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    symbol: Mapped[str] = mapped_column(String(32), index=True, nullable=False)
    asset_type: Mapped[str] = mapped_column(String(32), nullable=False)
    timeframe: Mapped[str] = mapped_column(String(16), default="1d", nullable=False)
    trade_date: Mapped[datetime] = mapped_column(Date, index=True, nullable=False)
    decision: Mapped[str] = mapped_column(String(32), nullable=False)
    risk_level: Mapped[str] = mapped_column(String(32), nullable=False)
    confidence: Mapped[float] = mapped_column(Float, nullable=False)
    note: Mapped[str | None] = mapped_column(Text)


class AnalysisBatchRecord(Base, TimestampMixin):
    __tablename__ = "analysis_batches"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    batch_id: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    source: Mapped[str | None] = mapped_column(String(64))
    timeframe: Mapped[str] = mapped_column(String(16), default="1d", nullable=False)
    trade_date: Mapped[datetime] = mapped_column(Date, index=True, nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    total_count: Mapped[int] = mapped_column(Integer, nullable=False)
    success_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    failed_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    started_at: Mapped[datetime | None] = mapped_column(DateTime)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime)
    error_message: Mapped[str | None] = mapped_column(Text)
    context_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)


class AnalysisBatchItemRecord(Base, TimestampMixin):
    __tablename__ = "analysis_batch_items"
    __table_args__ = (UniqueConstraint("batch_id", "run_id", name="uq_analysis_batch_items_batch_run"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    batch_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("analysis_batches.batch_id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    item_index: Mapped[int] = mapped_column(Integer, nullable=False)
    symbol: Mapped[str] = mapped_column(String(32), index=True, nullable=False)
    asset_type: Mapped[str] = mapped_column(String(32), nullable=False)
    timeframe: Mapped[str] = mapped_column(String(16), default="1d", nullable=False)
    trade_date: Mapped[datetime] = mapped_column(Date, index=True, nullable=False)
    run_id: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    error_message: Mapped[str | None] = mapped_column(Text)
    started_at: Mapped[datetime | None] = mapped_column(DateTime)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime)
    context_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)


class TaskRunRecord(Base, TimestampMixin):
    __tablename__ = "task_runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    run_id: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    task_name: Mapped[str] = mapped_column(String(80), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    started_at: Mapped[datetime | None] = mapped_column(DateTime)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime)
    error_message: Mapped[str | None] = mapped_column(Text)
    context_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)


class SymbolUniverseRecord(Base, TimestampMixin):
    __tablename__ = "symbol_universe"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    symbol: Mapped[str] = mapped_column(String(32), unique=True, index=True, nullable=False)
    name: Mapped[str | None] = mapped_column(String(128))
    asset_type: Mapped[str] = mapped_column(String(32), index=True, nullable=False)
    exchange: Mapped[str | None] = mapped_column(String(32), index=True)
    listed_status: Mapped[str] = mapped_column(String(32), default="ACTIVE", nullable=False)
    ts_code: Mapped[str | None] = mapped_column(String(32), index=True)
    area: Mapped[str | None] = mapped_column(String(64))
    industry_board: Mapped[str | None] = mapped_column(String(128), index=True)
    theme: Mapped[str | None] = mapped_column(String(128), index=True)
    market: Mapped[str | None] = mapped_column(String(64))
    list_date: Mapped[str | None] = mapped_column(String(16))
    source: Mapped[str] = mapped_column(String(64), nullable=False)
    metadata_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=beijing_now, nullable=False)


class SectorThemeMappingRecord(Base, TimestampMixin):
    __tablename__ = "sector_theme_mappings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    symbol: Mapped[str] = mapped_column(String(32), index=True, nullable=False)
    sector: Mapped[str | None] = mapped_column(String(128), index=True)
    industry: Mapped[str | None] = mapped_column(String(128), index=True)
    theme: Mapped[str | None] = mapped_column(String(128), index=True)
    concept: Mapped[str | None] = mapped_column(String(128), index=True)
    source: Mapped[str] = mapped_column(String(64), nullable=False)
    metadata_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=beijing_now, nullable=False)


class ScanJobRecord(Base, TimestampMixin):
    __tablename__ = "scan_jobs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    scan_id: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    scan_type: Mapped[str] = mapped_column(String(32), index=True, nullable=False)
    status: Mapped[str] = mapped_column(String(32), index=True, nullable=False)
    scope_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    total_items: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    success_items: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    failed_items: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    started_at: Mapped[datetime | None] = mapped_column(DateTime)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime)
    error_message: Mapped[str | None] = mapped_column(Text)


class ScanJobItemRecord(Base, TimestampMixin):
    __tablename__ = "scan_job_items"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    scan_id: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    symbol: Mapped[str] = mapped_column(String(32), index=True, nullable=False)
    asset_type: Mapped[str] = mapped_column(String(32), nullable=False)
    run_id: Mapped[str | None] = mapped_column(String(64), index=True)
    status: Mapped[str] = mapped_column(String(32), index=True, nullable=False)
    error_message: Mapped[str | None] = mapped_column(Text)
    context_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    started_at: Mapped[datetime | None] = mapped_column(DateTime)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime)


class LeaderCandidateRecord(Base, TimestampMixin):
    __tablename__ = "leader_candidates"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    scan_id: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    symbol: Mapped[str] = mapped_column(String(32), index=True, nullable=False)
    asset_type: Mapped[str] = mapped_column(String(32), nullable=False)
    sector: Mapped[str | None] = mapped_column(String(128), index=True)
    theme: Mapped[str | None] = mapped_column(String(128), index=True)
    rank_score: Mapped[float | None] = mapped_column(Float)
    reason_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    latest_run_id: Mapped[str | None] = mapped_column(String(64), index=True)


class WyckoffFunnelRunRecord(Base, TimestampMixin):
    __tablename__ = "wyckoff_funnel_runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    run_id: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    trade_date: Mapped[datetime] = mapped_column(Date, index=True, nullable=False)
    source_module: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    market_regime: Mapped[str] = mapped_column(String(32), index=True, nullable=False)
    status: Mapped[str] = mapped_column(String(32), index=True, nullable=False)
    universe_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    candidate_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    selected_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    input_summary_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    output_summary_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    started_at: Mapped[datetime | None] = mapped_column(DateTime)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime)
    error_message: Mapped[str | None] = mapped_column(Text)


class WyckoffSignalEventRecord(Base, TimestampMixin):
    __tablename__ = "wyckoff_signal_events"
    __table_args__ = (
        UniqueConstraint(
            "source_run_id",
            "symbol",
            "signal_type",
            "signal_date",
            name="uq_wyckoff_signal_event_source_symbol_signal_date",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    source_run_id: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    funnel_run_id: Mapped[str | None] = mapped_column(String(64), index=True)
    source_module: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    source_phase: Mapped[str | None] = mapped_column(String(64), index=True)
    symbol: Mapped[str] = mapped_column(String(32), index=True, nullable=False)
    asset_type: Mapped[str] = mapped_column(String(32), nullable=False)
    signal_date: Mapped[datetime] = mapped_column(Date, index=True, nullable=False)
    signal_type: Mapped[str] = mapped_column(String(32), index=True, nullable=False)
    channel: Mapped[str] = mapped_column(String(32), index=True, nullable=False)
    thesis_bucket: Mapped[str] = mapped_column(String(32), index=True, nullable=False)
    market_regime: Mapped[str] = mapped_column(String(32), index=True, nullable=False)
    status: Mapped[str] = mapped_column(String(32), index=True, nullable=False, default="PENDING")
    signal_score: Mapped[float] = mapped_column(Float, nullable=False)
    structure_score: Mapped[float] = mapped_column(Float, nullable=False)
    reference_price: Mapped[float | None] = mapped_column(Float)
    stop_loss_price: Mapped[float | None] = mapped_column(Float)
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime)
    expired_at: Mapped[datetime | None] = mapped_column(DateTime)
    evidence_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    outcome_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)


class WyckoffSignalHealthDailyRecord(Base, TimestampMixin):
    __tablename__ = "wyckoff_signal_health_daily"
    __table_args__ = (
        UniqueConstraint(
            "trade_date",
            "signal_type",
            "channel",
            "market_regime",
            name="uq_wyckoff_signal_health_dimensions",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    trade_date: Mapped[datetime] = mapped_column(Date, index=True, nullable=False)
    signal_type: Mapped[str] = mapped_column(String(32), index=True, nullable=False)
    channel: Mapped[str] = mapped_column(String(32), index=True, nullable=False)
    market_regime: Mapped[str] = mapped_column(String(32), index=True, nullable=False)
    sample_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    confirmed_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    failed_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    hit_rate: Mapped[float | None] = mapped_column(Float)
    avg_return_1d: Mapped[float | None] = mapped_column(Float)
    avg_return_3d: Mapped[float | None] = mapped_column(Float)
    avg_return_5d: Mapped[float | None] = mapped_column(Float)
    avg_return_10d: Mapped[float | None] = mapped_column(Float)
    avg_return_20d: Mapped[float | None] = mapped_column(Float)
    median_return: Mapped[float | None] = mapped_column(Float)
    big_win_rate: Mapped[float | None] = mapped_column(Float)
    big_loss_rate: Mapped[float | None] = mapped_column(Float)
    avg_mfe: Mapped[float | None] = mapped_column(Float)
    avg_mae: Mapped[float | None] = mapped_column(Float)
    metrics_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)


class WyckoffSignalRegistryRecord(Base):
    __tablename__ = "wyckoff_signal_registry"
    __table_args__ = (UniqueConstraint("signal_type", "track", name="uq_wyckoff_signal_registry_signal_track"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    signal_type: Mapped[str] = mapped_column(String(32), index=True, nullable=False)
    track: Mapped[str] = mapped_column(String(16), index=True, nullable=False)
    status: Mapped[str] = mapped_column(String(16), index=True, nullable=False, default="OBSERVING")
    weight_multiplier: Mapped[float] = mapped_column(Float, nullable=False, default=1.0)
    sample_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    hit_rate: Mapped[float | None] = mapped_column(Float)
    avg_return: Mapped[float | None] = mapped_column(Float)
    reason: Mapped[str] = mapped_column(Text, nullable=False, default="样本不足，继续观察。")
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=beijing_now, onupdate=beijing_now, nullable=False)


class WyckoffSignalPolicyShadowRunRecord(Base, TimestampMixin):
    __tablename__ = "wyckoff_signal_policy_shadow_runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    run_id: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    trade_date: Mapped[datetime] = mapped_column(Date, index=True, nullable=False)
    source_run_id: Mapped[str | None] = mapped_column(String(64), index=True)
    static_selection_json: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    dynamic_selection_json: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    added_symbols_json: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    removed_symbols_json: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    metrics_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)


class MarketDataSourceHealthRecord(Base, TimestampMixin):
    __tablename__ = "market_data_source_health"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    source: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    status: Mapped[str] = mapped_column(String(32), index=True, nullable=False)
    last_success_at: Mapped[datetime | None] = mapped_column(DateTime)
    last_failed_at: Mapped[datetime | None] = mapped_column(DateTime)
    latency_ms: Mapped[int | None] = mapped_column(Integer)
    error_message: Mapped[str | None] = mapped_column(Text)
    quota_state_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    field_coverage_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=beijing_now, nullable=False)


class DataSourceQuotaUsageRecord(Base, TimestampMixin):
    __tablename__ = "data_source_quota_usage"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    source: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    endpoint: Mapped[str] = mapped_column(String(128), nullable=False)
    quota_date: Mapped[datetime] = mapped_column(Date, index=True, nullable=False)
    scope: Mapped[str] = mapped_column(String(32), index=True, nullable=False)
    job_id: Mapped[str | None] = mapped_column(String(64), index=True)
    batch_id: Mapped[str | None] = mapped_column(String(64), index=True)
    token_slot: Mapped[str | None] = mapped_column(String(32), index=True)
    attempt_no: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    request_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    status: Mapped[str] = mapped_column(String(32), index=True, nullable=False)
    error_message: Mapped[str | None] = mapped_column(Text)
    metadata_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)


class DataSourceTokenStateRecord(Base, TimestampMixin):
    __tablename__ = "data_source_token_states"
    __table_args__ = (
        UniqueConstraint("source", "token_slot", name="uq_data_source_token_state_slot"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    source: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    token_slot: Mapped[str] = mapped_column(String(32), index=True, nullable=False)
    status: Mapped[str] = mapped_column(String(32), index=True, nullable=False, default="ACTIVE")
    daily_limit: Mapped[int | None] = mapped_column(Integer)
    daily_used: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    daily_window_date: Mapped[datetime | None] = mapped_column(Date)
    minute_used: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    minute_window_started_at: Mapped[datetime | None] = mapped_column(DateTime)
    cooldown_until: Mapped[datetime | None] = mapped_column(DateTime)
    consecutive_failures: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    last_success_at: Mapped[datetime | None] = mapped_column(DateTime)
    last_failed_at: Mapped[datetime | None] = mapped_column(DateTime)
    last_error: Mapped[str | None] = mapped_column(Text)
    selection_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=beijing_now, nullable=False)


class CandidateLifecycleRecord(Base, TimestampMixin):
    __tablename__ = "candidate_lifecycles"
    __table_args__ = (
        UniqueConstraint("trade_date", "symbol", name="uq_candidate_lifecycle_trade_symbol"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    trade_date: Mapped[datetime] = mapped_column(Date, index=True, nullable=False)
    symbol: Mapped[str] = mapped_column(String(32), index=True, nullable=False)
    asset_type: Mapped[str] = mapped_column(String(32), nullable=False, default="A_SHARE")
    source_run_id: Mapped[str | None] = mapped_column(String(64), index=True)
    candidate_tier: Mapped[str] = mapped_column(String(32), index=True, nullable=False, default="OBSERVATION")
    strategy_track: Mapped[str | None] = mapped_column(String(32), index=True)
    funnel_layer_reached: Mapped[str | None] = mapped_column(String(16))
    lifecycle_status: Mapped[str] = mapped_column(String(32), index=True, nullable=False, default="OBSERVING")
    latest_phase: Mapped[str | None] = mapped_column(String(32), index=True)
    trigger_price: Mapped[float | None] = mapped_column(Float)
    cancel_price: Mapped[float | None] = mapped_column(Float)
    risk_reward_ratio: Mapped[float | None] = mapped_column(Float)
    policy_version: Mapped[str | None] = mapped_column(String(64))
    shadow_diff_type: Mapped[str | None] = mapped_column(String(32))
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime)
    invalidated_at: Mapped[datetime | None] = mapped_column(DateTime)
    expired_at: Mapped[datetime | None] = mapped_column(DateTime)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime)
    evidence_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    phase_history_json: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=beijing_now, nullable=False)


class MarketDataJobRecord(Base, TimestampMixin):
    __tablename__ = "market_data_jobs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    job_id: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    job_type: Mapped[str] = mapped_column(String(32), index=True, nullable=False)
    status: Mapped[str] = mapped_column(String(32), index=True, nullable=False)
    scope_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    total_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    success_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    failed_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    started_at: Mapped[datetime | None] = mapped_column(DateTime)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime)
    error_message: Mapped[str | None] = mapped_column(Text)


class MarketDataJobItemRecord(Base, TimestampMixin):
    __tablename__ = "market_data_job_items"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    job_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("market_data_jobs.job_id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    symbol: Mapped[str] = mapped_column(String(32), index=True, nullable=False)
    asset_type: Mapped[str] = mapped_column(String(32), nullable=False)
    status: Mapped[str] = mapped_column(String(32), index=True, nullable=False)
    error_message: Mapped[str | None] = mapped_column(Text)
    source: Mapped[str | None] = mapped_column(String(64))
    context_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    started_at: Mapped[datetime | None] = mapped_column(DateTime)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime)


class MarketDailyQuoteRecord(Base, TimestampMixin):
    __tablename__ = "market_daily_quotes"
    __table_args__ = (
        UniqueConstraint("symbol", "asset_type", "trade_date", name="uq_market_daily_quotes_symbol_type_date"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    symbol: Mapped[str] = mapped_column(String(32), index=True, nullable=False)
    name: Mapped[str | None] = mapped_column(String(128))
    asset_type: Mapped[str] = mapped_column(String(32), index=True, nullable=False)
    trade_date: Mapped[datetime] = mapped_column(Date, index=True, nullable=False)
    latest_price: Mapped[float | None] = mapped_column(Float)
    change_pct: Mapped[float | None] = mapped_column(Float)
    market_cap: Mapped[float | None] = mapped_column(Float)
    turnover_amount: Mapped[float | None] = mapped_column(Float)
    main_net_inflow: Mapped[float | None] = mapped_column(Float)
    moneyflow_source: Mapped[str | None] = mapped_column(String(64), index=True)
    moneyflow_trade_date: Mapped[datetime | None] = mapped_column(Date, index=True)
    moneyflow_freshness_status: Mapped[str | None] = mapped_column(String(32))
    volume: Mapped[float | None] = mapped_column(Float)
    volume_ratio: Mapped[float | None] = mapped_column(Float)
    turnover_rate: Mapped[float | None] = mapped_column(Float)
    sector: Mapped[str | None] = mapped_column(String(128), index=True)
    industry: Mapped[str | None] = mapped_column(String(128), index=True)
    concept: Mapped[str | None] = mapped_column(String(128), index=True)
    source: Mapped[str] = mapped_column(String(64), nullable=False)
    raw_data_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=beijing_now, nullable=False)


class SectorFundFlowRecord(Base, TimestampMixin):
    __tablename__ = "sector_fund_flows"
    __table_args__ = (
        UniqueConstraint("trade_date", "scope", "sector_name", "source", name="uq_sector_fund_flows_date_scope_name_source"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    trade_date: Mapped[datetime] = mapped_column(Date, index=True, nullable=False)
    scope: Mapped[str] = mapped_column(String(32), index=True, nullable=False)
    sector_code: Mapped[str | None] = mapped_column(String(64), index=True)
    sector_name: Mapped[str] = mapped_column(String(128), index=True, nullable=False)
    main_net_inflow: Mapped[float | None] = mapped_column(Float)
    net_buy_amount: Mapped[float | None] = mapped_column(Float)
    net_sell_amount: Mapped[float | None] = mapped_column(Float)
    change_pct: Mapped[float | None] = mapped_column(Float)
    latest_price: Mapped[float | None] = mapped_column(Float)
    leader_stock: Mapped[str | None] = mapped_column(String(128))
    company_count: Mapped[int | None] = mapped_column(Integer)
    source: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    status: Mapped[str] = mapped_column(String(32), index=True, nullable=False)
    raw_data_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    fetched_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=beijing_now, nullable=False)


class ReportRecord(Base, TimestampMixin):
    __tablename__ = "report_records"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    run_id: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    symbol: Mapped[str] = mapped_column(String(32), index=True, nullable=False)
    asset_type: Mapped[str] = mapped_column(String(32), nullable=False)
    trade_date: Mapped[datetime] = mapped_column(Date, index=True, nullable=False)
    report_type: Mapped[str] = mapped_column(String(32), index=True, nullable=False)
    summary: Mapped[str | None] = mapped_column(Text)
    markdown: Mapped[str | None] = mapped_column(Text)
    report_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)


class RecommendationPerformanceRecord(Base, TimestampMixin):
    __tablename__ = "recommendation_performance"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    run_id: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    symbol: Mapped[str] = mapped_column(String(32), index=True, nullable=False)
    asset_type: Mapped[str] = mapped_column(String(32), nullable=False)
    trade_date: Mapped[datetime] = mapped_column(Date, index=True, nullable=False)
    decision: Mapped[str] = mapped_column(String(32), nullable=False)
    source_module: Mapped[str] = mapped_column(
        String(64),
        default="WORKBENCH",
        server_default="WORKBENCH",
        index=True,
        nullable=False,
    )
    source_phase: Mapped[str | None] = mapped_column(String(64))
    source_run_id: Mapped[str | None] = mapped_column(String(64), index=True)
    source_ref_json: Mapped[dict | None] = mapped_column(JSONB)
    recommendation_reason_json: Mapped[dict | None] = mapped_column(JSONB)
    return_1d: Mapped[float | None] = mapped_column(Float)
    return_3d: Mapped[float | None] = mapped_column(Float)
    return_5d: Mapped[float | None] = mapped_column(Float)
    return_10d: Mapped[float | None] = mapped_column(Float)
    return_20d: Mapped[float | None] = mapped_column(Float)
    mfe_pct: Mapped[float | None] = mapped_column(Float)
    mae_pct: Mapped[float | None] = mapped_column(Float)
    benchmark_return_1d: Mapped[float | None] = mapped_column(Float)
    benchmark_return_3d: Mapped[float | None] = mapped_column(Float)
    benchmark_return_5d: Mapped[float | None] = mapped_column(Float)
    excess_return_1d: Mapped[float | None] = mapped_column(Float)
    excess_return_3d: Mapped[float | None] = mapped_column(Float)
    excess_return_5d: Mapped[float | None] = mapped_column(Float)
    adjusted_excess_return_1d: Mapped[float | None] = mapped_column(Float)
    adjusted_excess_return_3d: Mapped[float | None] = mapped_column(Float)
    adjusted_excess_return_5d: Mapped[float | None] = mapped_column(Float)
    cost_rate: Mapped[float | None] = mapped_column(Float)
    hit_policy: Mapped[str | None] = mapped_column(String(64), index=True)
    max_drawdown: Mapped[float | None] = mapped_column(Float)
    stop_loss_triggered: Mapped[bool | None] = mapped_column(Boolean)
    expectation_hit: Mapped[bool | None] = mapped_column(Boolean)
    metrics_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    archived_at: Mapped[datetime | None] = mapped_column(DateTime, index=True)
    archived_reason: Mapped[str | None] = mapped_column(Text)


class PostMarketReviewRecord(Base, TimestampMixin):
    __tablename__ = "post_market_reviews"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    trade_date: Mapped[datetime] = mapped_column(Date, index=True, nullable=False)
    success_attribution_json: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    failure_attribution_json: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    tomorrow_watch_json: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    summary: Mapped[str | None] = mapped_column(Text)
    source: Mapped[str] = mapped_column(String(64), nullable=False, default="LEARNING_LOOP")


class MlSampleRecord(Base, TimestampMixin):
    __tablename__ = "ml_samples"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    run_id: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    symbol: Mapped[str] = mapped_column(String(32), index=True, nullable=False)
    trade_date: Mapped[datetime] = mapped_column(Date, index=True, nullable=False)
    label: Mapped[str | None] = mapped_column(String(64))
    feature_snapshot_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    sample_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)


class MlModelVersionRecord(Base, TimestampMixin):
    __tablename__ = "ml_model_versions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    model_id: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    engine: Mapped[str] = mapped_column(String(32), index=True, nullable=False)
    status: Mapped[str] = mapped_column(String(32), index=True, nullable=False)
    review_status: Mapped[str] = mapped_column(String(32), index=True, nullable=False, default="PENDING_REVIEW")
    publish_status: Mapped[str] = mapped_column(String(32), index=True, nullable=False, default="DRAFT")
    artifact_dir: Mapped[str] = mapped_column(Text, nullable=False)
    sample_count: Mapped[int] = mapped_column(Integer, nullable=False)
    feature_names_json: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    target_names_json: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    submodels_json: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    metrics_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    training_window_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    error_message: Mapped[str | None] = mapped_column(Text)
    published_at: Mapped[datetime | None] = mapped_column(DateTime)


class CandidateRuleChangeRecord(Base, TimestampMixin):
    __tablename__ = "candidate_rule_changes"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    rule_key: Mapped[str] = mapped_column(String(128), index=True, nullable=False)
    source: Mapped[str] = mapped_column(String(32), index=True, nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    rule_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    review_status: Mapped[str] = mapped_column(String(32), default="PENDING_REVIEW", nullable=False)
    review_note: Mapped[str | None] = mapped_column(Text)
    offline_backtest_result_json: Mapped[dict | None] = mapped_column(JSONB)


class OfflineBacktestRunRecord(Base, TimestampMixin):
    __tablename__ = "offline_backtest_runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    run_id: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    candidate_rule_id: Mapped[int | None] = mapped_column(Integer, index=True)
    status: Mapped[str] = mapped_column(String(32), index=True, nullable=False)
    started_at: Mapped[datetime | None] = mapped_column(DateTime)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime)
    metrics_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    error_message: Mapped[str | None] = mapped_column(Text)


class TradingSessionRunRecord(Base, TimestampMixin):
    __tablename__ = "trading_session_runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    run_id: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    session_phase: Mapped[str] = mapped_column(String(32), index=True, nullable=False)
    trade_date: Mapped[datetime] = mapped_column(Date, index=True, nullable=False)
    status: Mapped[str] = mapped_column(String(32), index=True, nullable=False)
    unavailable_reason: Mapped[str | None] = mapped_column(Text)
    input_snapshot_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    output_summary_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    error_message: Mapped[str | None] = mapped_column(Text)
    started_at: Mapped[datetime | None] = mapped_column(DateTime)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime)


class TradePlanRecord(Base, TimestampMixin):
    __tablename__ = "trade_plans"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    plan_id: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    symbol: Mapped[str] = mapped_column(String(32), index=True, nullable=False)
    name: Mapped[str | None] = mapped_column(String(128))
    asset_type: Mapped[str] = mapped_column(String(32), index=True, nullable=False, default="A_SHARE")
    trade_date: Mapped[datetime] = mapped_column(Date, index=True, nullable=False)
    source_run_id: Mapped[str | None] = mapped_column(String(64), index=True)
    source_phase: Mapped[str] = mapped_column(String(32), index=True, nullable=False)
    status: Mapped[str] = mapped_column(String(32), index=True, nullable=False, default="WAITING")
    decision: Mapped[str | None] = mapped_column(String(32))
    entry_price_low: Mapped[float | None] = mapped_column(Float)
    entry_price_high: Mapped[float | None] = mapped_column(Float)
    trigger_price: Mapped[float | None] = mapped_column(Float)
    stop_loss_price: Mapped[float | None] = mapped_column(Float)
    take_profit_price: Mapped[float | None] = mapped_column(Float)
    max_position_pct: Mapped[float | None] = mapped_column(Float)
    risk_reward_ratio: Mapped[float | None] = mapped_column(Float)
    horizon_days: Mapped[int] = mapped_column(Integer, nullable=False, default=10)
    expires_on: Mapped[datetime | None] = mapped_column(Date, index=True)
    triggered_at: Mapped[datetime | None] = mapped_column(DateTime)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime)
    latest_price: Mapped[float | None] = mapped_column(Float)
    evidence_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=beijing_now, nullable=False)


class TradePlanEventRecord(Base, TimestampMixin):
    __tablename__ = "trade_plan_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    plan_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("trade_plans.plan_id", ondelete="CASCADE"), index=True, nullable=False
    )
    event_date: Mapped[datetime] = mapped_column(Date, index=True, nullable=False)
    phase: Mapped[str] = mapped_column(String(32), index=True, nullable=False)
    event_type: Mapped[str] = mapped_column(String(32), index=True, nullable=False)
    from_status: Mapped[str | None] = mapped_column(String(32))
    to_status: Mapped[str | None] = mapped_column(String(32))
    price: Mapped[float | None] = mapped_column(Float)
    quantity: Mapped[int | None] = mapped_column(Integer)
    reason: Mapped[str | None] = mapped_column(Text)
    details_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)


class SimulationPositionRecord(Base, TimestampMixin):
    __tablename__ = "simulation_positions"
    __table_args__ = (UniqueConstraint("plan_id", name="uq_simulation_positions_plan_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    plan_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("trade_plans.plan_id", ondelete="CASCADE"), index=True, nullable=False
    )
    symbol: Mapped[str] = mapped_column(String(32), index=True, nullable=False)
    asset_type: Mapped[str] = mapped_column(String(32), nullable=False, default="A_SHARE")
    status: Mapped[str] = mapped_column(String(32), index=True, nullable=False, default="OPEN")
    opened_on: Mapped[datetime] = mapped_column(Date, index=True, nullable=False)
    closed_on: Mapped[datetime | None] = mapped_column(Date, index=True)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    available_quantity: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    average_cost: Mapped[float] = mapped_column(Float, nullable=False)
    current_price: Mapped[float | None] = mapped_column(Float)
    market_value: Mapped[float | None] = mapped_column(Float)
    realized_pnl: Mapped[float] = mapped_column(Float, nullable=False, default=0)
    unrealized_pnl: Mapped[float | None] = mapped_column(Float)
    stop_loss_price: Mapped[float | None] = mapped_column(Float)
    take_profit_price: Mapped[float | None] = mapped_column(Float)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=beijing_now, nullable=False)


class SimulationFillRecord(Base, TimestampMixin):
    __tablename__ = "simulated_fills"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    fill_id: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    plan_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("trade_plans.plan_id", ondelete="CASCADE"), index=True, nullable=False
    )
    symbol: Mapped[str] = mapped_column(String(32), index=True, nullable=False)
    trade_date: Mapped[datetime] = mapped_column(Date, index=True, nullable=False)
    phase: Mapped[str] = mapped_column(String(32), index=True, nullable=False)
    side: Mapped[str] = mapped_column(String(8), index=True, nullable=False)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    reference_price: Mapped[float] = mapped_column(Float, nullable=False)
    fill_price: Mapped[float] = mapped_column(Float, nullable=False)
    fee_amount: Mapped[float] = mapped_column(Float, nullable=False, default=0)
    slippage_bps: Mapped[float] = mapped_column(Float, nullable=False, default=8)
    reason: Mapped[str | None] = mapped_column(Text)


class EventSourceRecord(Base, TimestampMixin):
    __tablename__ = "event_sources"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    source_name: Mapped[str] = mapped_column(String(128), index=True, nullable=False)
    source_type: Mapped[str] = mapped_column(String(32), nullable=False)
    url: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(32), default="UNKNOWN", nullable=False)
    metadata_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)


class EventFetchJobRecord(Base, TimestampMixin):
    __tablename__ = "event_fetch_jobs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    job_id: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    mode: Mapped[str] = mapped_column(String(32), default="DEEP_RESEARCH", nullable=False)
    status: Mapped[str] = mapped_column(String(32), index=True, nullable=False)
    budget_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    stats_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    agent_summary_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    error_message: Mapped[str | None] = mapped_column(Text)
    started_at: Mapped[datetime | None] = mapped_column(DateTime)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime)


class EventFetchSourceItemRecord(Base, TimestampMixin):
    __tablename__ = "event_fetch_source_items"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    job_id: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    source_name: Mapped[str] = mapped_column(String(128), index=True, nullable=False)
    source_type: Mapped[str] = mapped_column(String(32), nullable=False)
    status: Mapped[str] = mapped_column(String(32), index=True, nullable=False)
    url: Mapped[str | None] = mapped_column(Text)
    fetched_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    kept_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    duration_ms: Mapped[int | None] = mapped_column(Integer)
    error_message: Mapped[str | None] = mapped_column(Text)
    metadata_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)


class EventRawEvidenceRecord(Base, TimestampMixin):
    __tablename__ = "event_raw_evidence"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    job_id: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    source_name: Mapped[str] = mapped_column(String(128), index=True, nullable=False)
    source_type: Mapped[str] = mapped_column(String(32), nullable=False)
    title: Mapped[str] = mapped_column(String(512), nullable=False)
    summary: Mapped[str | None] = mapped_column(Text)
    content_excerpt: Mapped[str | None] = mapped_column(Text)
    source_url: Mapped[str | None] = mapped_column(Text)
    published_at: Mapped[datetime | None] = mapped_column(DateTime)
    evidence_hash: Mapped[str] = mapped_column(String(128), index=True, nullable=False)
    quality_score: Mapped[float | None] = mapped_column(Float)
    raw_payload_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)


class EventAgentArtifactRecord(Base, TimestampMixin):
    __tablename__ = "event_agent_artifacts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    job_id: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    stage: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    status: Mapped[str] = mapped_column(String(32), index=True, nullable=False)
    model_provider: Mapped[str | None] = mapped_column(String(64))
    model_name: Mapped[str | None] = mapped_column(String(128))
    prompt_version: Mapped[str | None] = mapped_column(String(64))
    input_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    output_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    error_message: Mapped[str | None] = mapped_column(Text)


class MarketEventRecord(Base, TimestampMixin):
    __tablename__ = "market_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    event_id: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    source_id: Mapped[int | None] = mapped_column(Integer, index=True)
    event_type: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    title: Mapped[str] = mapped_column(String(256), nullable=False)
    summary: Mapped[str | None] = mapped_column(Text)
    occurred_at: Mapped[datetime | None] = mapped_column(DateTime)
    direction: Mapped[str | None] = mapped_column(String(32))
    strength: Mapped[float | None] = mapped_column(Float)
    time_decay: Mapped[str | None] = mapped_column(String(32))
    raw_event_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)


class EventSectorImpactRecord(Base, TimestampMixin):
    __tablename__ = "event_sector_impacts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    event_id: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    sector: Mapped[str] = mapped_column(String(128), index=True, nullable=False)
    direction: Mapped[str] = mapped_column(String(32), nullable=False)
    strength: Mapped[float | None] = mapped_column(Float)
    rationale: Mapped[str | None] = mapped_column(Text)
    evidence_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)


class EventSymbolImpactRecord(Base, TimestampMixin):
    __tablename__ = "event_symbol_impacts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    event_id: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    symbol: Mapped[str] = mapped_column(String(32), index=True, nullable=False)
    sector: Mapped[str | None] = mapped_column(String(128), index=True)
    direction: Mapped[str] = mapped_column(String(32), nullable=False)
    strength: Mapped[float | None] = mapped_column(Float)
    rationale: Mapped[str | None] = mapped_column(Text)
    evidence_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
