from datetime import date, datetime

from sqlalchemy import Boolean, Date, DateTime, Float, Index, Integer, String, Text, UniqueConstraint, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.time import beijing_now
from app.db.session import Base


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(DateTime, default=beijing_now, nullable=False)


class SymbolUniverseRecord(Base, TimestampMixin):
    __tablename__ = "symbol_universe"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    symbol: Mapped[str] = mapped_column(String(32), unique=True, index=True, nullable=False)
    name: Mapped[str | None] = mapped_column(String(128))
    asset_type: Mapped[str] = mapped_column(String(32), index=True, nullable=False, default="A_SHARE")
    exchange: Mapped[str | None] = mapped_column(String(32), index=True)
    listed_status: Mapped[str] = mapped_column(String(32), default="ACTIVE", nullable=False)
    ts_code: Mapped[str | None] = mapped_column(String(32), index=True)
    area: Mapped[str | None] = mapped_column(String(64))
    industry_board: Mapped[str | None] = mapped_column(String(128), index=True)
    theme: Mapped[str | None] = mapped_column(String(128), index=True)
    market: Mapped[str | None] = mapped_column(String(64))
    list_date: Mapped[str | None] = mapped_column(String(16))
    listed_on: Mapped[date | None] = mapped_column(Date, index=True)
    delisted_on: Mapped[date | None] = mapped_column(Date, index=True)
    source: Mapped[str] = mapped_column(String(64), nullable=False)
    metadata_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=beijing_now, nullable=False)


class DailyBarRecord(Base, TimestampMixin):
    __tablename__ = "daily_bars"
    __table_args__ = (UniqueConstraint("symbol", "trade_date", name="uq_daily_bars_symbol_date"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    symbol: Mapped[str] = mapped_column(String(32), index=True, nullable=False)
    trade_date: Mapped[datetime] = mapped_column(Date, index=True, nullable=False)
    open: Mapped[float] = mapped_column(Float, nullable=False)
    high: Mapped[float] = mapped_column(Float, nullable=False)
    low: Mapped[float] = mapped_column(Float, nullable=False)
    close: Mapped[float] = mapped_column(Float, nullable=False)
    pre_close: Mapped[float | None] = mapped_column(Float)
    volume: Mapped[float] = mapped_column(Float, nullable=False)
    amount: Mapped[float | None] = mapped_column(Float)
    turnover_rate: Mapped[float | None] = mapped_column(Float)
    adj_factor: Mapped[float | None] = mapped_column(Float)
    qfq_open: Mapped[float | None] = mapped_column(Float)
    qfq_high: Mapped[float | None] = mapped_column(Float)
    qfq_low: Mapped[float | None] = mapped_column(Float)
    qfq_close: Mapped[float | None] = mapped_column(Float)
    trade_status: Mapped[str] = mapped_column(String(16), index=True, nullable=False, default="UNKNOWN")
    is_st: Mapped[bool | None] = mapped_column(Boolean, index=True)
    source: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    quality_status: Mapped[str] = mapped_column(String(32), index=True, nullable=False, default="VALID")
    fetched_at: Mapped[datetime] = mapped_column(DateTime, default=beijing_now, nullable=False)
    raw_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)


class QuoteSnapshotRecord(Base, TimestampMixin):
    __tablename__ = "quote_snapshots"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    snapshot_id: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    symbol: Mapped[str] = mapped_column(String(32), index=True, nullable=False)
    trade_date: Mapped[datetime] = mapped_column(Date, index=True, nullable=False)
    phase: Mapped[str] = mapped_column(String(32), index=True, nullable=False)
    quote_time: Mapped[datetime | None] = mapped_column(DateTime, index=True)
    last_price: Mapped[float] = mapped_column(Float, nullable=False)
    open: Mapped[float | None] = mapped_column(Float)
    high: Mapped[float | None] = mapped_column(Float)
    low: Mapped[float | None] = mapped_column(Float)
    pre_close: Mapped[float | None] = mapped_column(Float)
    volume: Mapped[float | None] = mapped_column(Float)
    amount: Mapped[float | None] = mapped_column(Float)
    source: Mapped[str] = mapped_column(String(64), nullable=False)
    raw_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)


class MarketRegimeRecord(Base, TimestampMixin):
    __tablename__ = "market_regimes"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    trade_date: Mapped[datetime] = mapped_column(Date, unique=True, index=True, nullable=False)
    regime: Mapped[str] = mapped_column(String(32), index=True, nullable=False)
    sentiment_phase: Mapped[str] = mapped_column(String(32), index=True, nullable=False)
    breadth: Mapped[float | None] = mapped_column(Float)
    limit_up_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    limit_down_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    score: Mapped[float] = mapped_column(Float, nullable=False, default=50)
    evidence_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)


class SectorStateRecord(Base, TimestampMixin):
    __tablename__ = "sector_states"
    __table_args__ = (UniqueConstraint("trade_date", "sector", name="uq_sector_states_date_sector"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    trade_date: Mapped[datetime] = mapped_column(Date, index=True, nullable=False)
    sector: Mapped[str] = mapped_column(String(128), index=True, nullable=False)
    state: Mapped[str] = mapped_column(String(32), index=True, nullable=False)
    strength: Mapped[float] = mapped_column(Float, nullable=False)
    persistence_days: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    breadth: Mapped[float | None] = mapped_column(Float)
    evidence_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)


class StrategyVersionRecord(Base, TimestampMixin):
    __tablename__ = "strategy_versions"
    __table_args__ = (
        UniqueConstraint("strategy_key", "version", name="uq_strategy_versions_key_version"),
        Index(
            "uq_strategy_versions_current_key",
            "strategy_key",
            unique=True,
            postgresql_where=text("retired_at IS NULL"),
            sqlite_where=text("retired_at IS NULL"),
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    strategy_key: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    version: Mapped[str] = mapped_column(String(32), nullable=False)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    status: Mapped[str] = mapped_column(String(32), index=True, nullable=False)
    parameters_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    backtest_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    source_note: Mapped[str] = mapped_column(Text, nullable=False)
    effective_from: Mapped[datetime | None] = mapped_column(Date)
    retired_at: Mapped[datetime | None] = mapped_column(DateTime)


class DailyPlanRunRecord(Base, TimestampMixin):
    __tablename__ = "daily_plan_runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    run_id: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    trade_date: Mapped[datetime] = mapped_column(Date, unique=True, index=True, nullable=False)
    status: Mapped[str] = mapped_column(String(32), index=True, nullable=False)
    completed_steps_json: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    summary_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    started_at: Mapped[datetime | None] = mapped_column(DateTime)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime)
    error_message: Mapped[str | None] = mapped_column(Text)


class TradeThesisRecord(Base, TimestampMixin):
    __tablename__ = "trade_theses"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    thesis_id: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    symbol: Mapped[str] = mapped_column(String(32), index=True, nullable=False)
    name: Mapped[str | None] = mapped_column(String(128))
    sector: Mapped[str | None] = mapped_column(String(128), index=True)
    origin: Mapped[str] = mapped_column(String(32), index=True, nullable=False)
    strategy_key: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    strategy_version: Mapped[str] = mapped_column(String(32), nullable=False)
    strategy_family: Mapped[str | None] = mapped_column(String(64), index=True)
    route_regime: Mapped[str | None] = mapped_column(String(32), index=True)
    filter_version: Mapped[str | None] = mapped_column(String(32), index=True)
    market_breadth_60: Mapped[float | None] = mapped_column(Float)
    signal_date: Mapped[datetime] = mapped_column(Date, index=True, nullable=False)
    status: Mapped[str] = mapped_column(String(32), index=True, nullable=False)
    score: Mapped[float] = mapped_column(Float, nullable=False)
    reference_price: Mapped[float] = mapped_column(Float, nullable=False)
    entry_low: Mapped[float] = mapped_column(Float, nullable=False)
    entry_high: Mapped[float] = mapped_column(Float, nullable=False)
    stop_loss: Mapped[float] = mapped_column(Float, nullable=False)
    take_profit_1: Mapped[float] = mapped_column(Float, nullable=False)
    take_profit_2: Mapped[float | None] = mapped_column(Float)
    expected_return: Mapped[float | None] = mapped_column(Float)
    expected_drawdown: Mapped[float | None] = mapped_column(Float)
    historical_win_rate: Mapped[float | None] = mapped_column(Float)
    max_holding_days: Mapped[int] = mapped_column(Integer, nullable=False, default=20)
    valid_until: Mapped[datetime] = mapped_column(Date, index=True, nullable=False)
    reasons_json: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    counter_evidence_json: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    features_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime)


class RecommendationOutcomeRecord(Base, TimestampMixin):
    __tablename__ = "recommendation_outcomes"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    thesis_id: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    return_1d: Mapped[float | None] = mapped_column(Float)
    return_3d: Mapped[float | None] = mapped_column(Float)
    return_5d: Mapped[float | None] = mapped_column(Float)
    return_10d: Mapped[float | None] = mapped_column(Float)
    return_20d: Mapped[float | None] = mapped_column(Float)
    mfe_pct: Mapped[float | None] = mapped_column(Float)
    mae_pct: Mapped[float | None] = mapped_column(Float)
    first_hit: Mapped[str | None] = mapped_column(String(32))
    first_hit_date: Mapped[datetime | None] = mapped_column(Date)
    maturity_status: Mapped[str] = mapped_column(String(32), index=True, nullable=False, default="PENDING")
    details_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=beijing_now, nullable=False)


class StrategyResearchSampleRecord(Base, TimestampMixin):
    __tablename__ = "strategy_research_samples"
    __table_args__ = (
        UniqueConstraint(
            "strategy_key",
            "strategy_version",
            "symbol",
            "signal_date",
            "source_type",
            name="uq_strategy_research_sample_identity",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    sample_id: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    strategy_key: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    strategy_version: Mapped[str] = mapped_column(String(32), nullable=False)
    strategy_family: Mapped[str | None] = mapped_column(String(64), index=True)
    route_regime: Mapped[str | None] = mapped_column(String(32), index=True)
    filter_version: Mapped[str | None] = mapped_column(String(32), index=True)
    market_breadth_60: Mapped[float | None] = mapped_column(Float)
    symbol: Mapped[str] = mapped_column(String(32), index=True, nullable=False)
    signal_date: Mapped[datetime] = mapped_column(Date, index=True, nullable=False)
    mature_date: Mapped[datetime] = mapped_column(Date, index=True, nullable=False)
    source_type: Mapped[str] = mapped_column(String(32), index=True, nullable=False)
    reference_price: Mapped[float] = mapped_column(Float, nullable=False)
    return_1d: Mapped[float | None] = mapped_column(Float)
    return_3d: Mapped[float | None] = mapped_column(Float)
    return_5d: Mapped[float | None] = mapped_column(Float)
    return_10d: Mapped[float | None] = mapped_column(Float)
    return_20d: Mapped[float | None] = mapped_column(Float)
    mfe_pct: Mapped[float | None] = mapped_column(Float)
    mae_pct: Mapped[float | None] = mapped_column(Float)
    first_hit: Mapped[str | None] = mapped_column(String(32))
    score: Mapped[float] = mapped_column(Float, nullable=False)
    details_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)


class PositionRecord(Base, TimestampMixin):
    __tablename__ = "positions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    position_id: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    thesis_id: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    symbol: Mapped[str] = mapped_column(String(32), index=True, nullable=False)
    name: Mapped[str | None] = mapped_column(String(128))
    sector: Mapped[str | None] = mapped_column(String(128), index=True)
    status: Mapped[str] = mapped_column(String(32), index=True, nullable=False, default="OPEN")
    opened_on: Mapped[datetime] = mapped_column(Date, index=True, nullable=False)
    closed_on: Mapped[datetime | None] = mapped_column(Date, index=True)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    available_quantity: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    average_cost: Mapped[float] = mapped_column(Float, nullable=False)
    position_pct: Mapped[float] = mapped_column(Float, nullable=False, default=10.0)
    current_price: Mapped[float | None] = mapped_column(Float)
    stop_loss: Mapped[float] = mapped_column(Float, nullable=False)
    take_profit_1: Mapped[float] = mapped_column(Float, nullable=False)
    take_profit_2: Mapped[float | None] = mapped_column(Float)
    highest_price: Mapped[float | None] = mapped_column(Float)
    holding_days: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    latest_action: Mapped[str] = mapped_column(String(32), nullable=False, default="HOLD")
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=beijing_now, nullable=False)


class PositionEventRecord(Base, TimestampMixin):
    __tablename__ = "position_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    event_id: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    position_id: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    trade_date: Mapped[datetime] = mapped_column(Date, index=True, nullable=False)
    action: Mapped[str] = mapped_column(String(32), index=True, nullable=False)
    price: Mapped[float | None] = mapped_column(Float)
    quantity: Mapped[int | None] = mapped_column(Integer)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    details_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)


class DeepAnalysisRecord(Base, TimestampMixin):
    __tablename__ = "deep_analyses"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    run_id: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    trade_date: Mapped[datetime] = mapped_column(Date, index=True, nullable=False)
    symbols_json: Mapped[list] = mapped_column(JSONB, nullable=False)
    context_text: Mapped[str] = mapped_column(Text, nullable=False, default="")
    status: Mapped[str] = mapped_column(String(32), index=True, nullable=False)
    local_analysis_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    strategy_audit_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    event_research_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    error_message: Mapped[str | None] = mapped_column(Text)


class DeepAnalysisMessageRecord(Base, TimestampMixin):
    __tablename__ = "deep_analysis_messages"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    message_id: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    run_id: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    question: Mapped[str] = mapped_column(Text, nullable=False)
    answer_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)


class NewsMaterialRecord(Base, TimestampMixin):
    __tablename__ = "news_materials"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    material_id: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    discovery_url: Mapped[str] = mapped_column(Text, nullable=False)
    canonical_url: Mapped[str] = mapped_column(Text, unique=True, index=True, nullable=False)
    publisher_name: Mapped[str] = mapped_column(String(128), index=True, nullable=False)
    publisher_domain: Mapped[str] = mapped_column(String(128), index=True, nullable=False)
    source_level: Mapped[str] = mapped_column(String(32), index=True, nullable=False)
    content_role: Mapped[str] = mapped_column(String(32), index=True, nullable=False)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    summary: Mapped[str | None] = mapped_column(Text)
    body_text: Mapped[str | None] = mapped_column(Text)
    content_type: Mapped[str] = mapped_column(String(32), nullable=False, default="HTML")
    published_at: Mapped[datetime] = mapped_column(DateTime, index=True, nullable=False)
    discovered_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=beijing_now)
    fetched_at: Mapped[datetime | None] = mapped_column(DateTime)
    fetch_status: Mapped[str] = mapped_column(String(32), index=True, nullable=False, default="DISCOVERED")
    body_status: Mapped[str] = mapped_column(String(32), index=True, nullable=False, default="MISSING")
    content_hash: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    raw_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)


class NewsEventRecord(Base, TimestampMixin):
    __tablename__ = "news_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    event_id: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    event_key: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    summary: Mapped[str | None] = mapped_column(Text)
    event_type: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    published_at: Mapped[datetime] = mapped_column(DateTime, index=True, nullable=False)
    occurred_at: Mapped[datetime | None] = mapped_column(DateTime)
    source_name: Mapped[str] = mapped_column(String(128), index=True, nullable=False)
    source_url: Mapped[str] = mapped_column(Text, nullable=False)
    source_level: Mapped[str] = mapped_column(String(32), index=True, nullable=False)
    source_type: Mapped[str] = mapped_column(String(32), index=True, nullable=False)
    original_publisher: Mapped[str | None] = mapped_column(String(128))
    discovered_by: Mapped[str | None] = mapped_column(String(64))
    official_source_url: Mapped[str | None] = mapped_column(Text)
    verification_status: Mapped[str] = mapped_column(String(32), index=True, nullable=False)
    verification_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    content_role: Mapped[str] = mapped_column(String(32), index=True, nullable=False, default="DISCOVERY")
    evidence_grade: Mapped[str] = mapped_column(String(32), index=True, nullable=False, default="DISCOVERY")
    available_at: Mapped[datetime] = mapped_column(DateTime, index=True, nullable=False, default=beijing_now)
    selection_eligible: Mapped[bool] = mapped_column(Boolean, index=True, nullable=False, default=False)
    risk_level: Mapped[str] = mapped_column(String(32), index=True, nullable=False, default="LOW")
    effective_until: Mapped[datetime | None] = mapped_column(DateTime)
    raw_content_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    fact_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    expectation_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    causal_chain_json: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    counter_evidence_json: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    raw_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)


class EventImpactRecord(Base, TimestampMixin):
    __tablename__ = "event_impacts"
    __table_args__ = (UniqueConstraint("event_id", "symbol", "sector", name="uq_event_impact_target"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    event_id: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    symbol: Mapped[str | None] = mapped_column(String(32), index=True)
    sector: Mapped[str | None] = mapped_column(String(128), index=True)
    impact_direction: Mapped[str] = mapped_column(String(32), nullable=False, default="NEUTRAL")
    impact_level: Mapped[str] = mapped_column(String(32), nullable=False, default="LOW")
    confidence: Mapped[float] = mapped_column(Float, nullable=False, default=0.5)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    is_hard_risk: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)


class EventEvidenceRecord(Base, TimestampMixin):
    __tablename__ = "event_evidence"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    evidence_id: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    event_id: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    material_id: Mapped[str | None] = mapped_column(String(64), index=True)
    source_name: Mapped[str] = mapped_column(String(128), nullable=False)
    source_url: Mapped[str] = mapped_column(Text, nullable=False)
    published_at: Mapped[datetime | None] = mapped_column(DateTime)
    evidence_type: Mapped[str] = mapped_column(String(32), nullable=False)
    verification_result: Mapped[str] = mapped_column(String(32), nullable=False)
    content_hash: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    excerpt_text: Mapped[str | None] = mapped_column(Text)
    locator: Mapped[str | None] = mapped_column(String(256))


class ModelVersionRecord(Base, TimestampMixin):
    __tablename__ = "model_versions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    model_id: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    status: Mapped[str] = mapped_column(String(32), index=True, nullable=False)
    sample_count: Mapped[int] = mapped_column(Integer, nullable=False)
    metrics_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    artifact_path: Mapped[str | None] = mapped_column(Text)
    reviewed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    published_at: Mapped[datetime | None] = mapped_column(DateTime)


class MarketDataSourceHealthRecord(Base, TimestampMixin):
    __tablename__ = "market_data_source_health"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    source: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    last_success_at: Mapped[datetime | None] = mapped_column(DateTime)
    last_failed_at: Mapped[datetime | None] = mapped_column(DateTime)
    latency_ms: Mapped[int | None] = mapped_column(Integer)
    error_message: Mapped[str | None] = mapped_column(Text)
    quota_state_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    field_coverage_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=beijing_now, nullable=False)


class MarketDataBackfillEventRecord(Base, TimestampMixin):
    __tablename__ = "market_data_backfill_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    event_id: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    source: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    task_type: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    status: Mapped[str] = mapped_column(String(32), index=True, nullable=False)
    window_start: Mapped[date | None] = mapped_column(Date, index=True)
    window_end: Mapped[date | None] = mapped_column(Date, index=True)
    target_dates_json: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    batch_limit: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    requested: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    completed: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    failed: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    inserted: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    updated: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    coverage_before: Mapped[float | None] = mapped_column(Float)
    coverage_after: Mapped[float | None] = mapped_column(Float)
    duration_ms: Mapped[int | None] = mapped_column(Integer)
    lesson_note: Mapped[str | None] = mapped_column(Text)
    stats_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)


class DataSourceTokenStateRecord(Base, TimestampMixin):
    __tablename__ = "data_source_token_states"
    __table_args__ = (UniqueConstraint("source", "token_slot", name="uq_data_source_token_slot"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    source: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    token_slot: Mapped[str] = mapped_column(String(64), nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    daily_used: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    daily_window_date: Mapped[datetime | None] = mapped_column(Date)
    minute_used: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    minute_window_started_at: Mapped[datetime | None] = mapped_column(DateTime)
    failure_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    cooldown_until: Mapped[datetime | None] = mapped_column(DateTime)
    last_error: Mapped[str | None] = mapped_column(Text)
    last_selected_at: Mapped[datetime | None] = mapped_column(DateTime)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=beijing_now, nullable=False)


class DataSourceUsageEventRecord(Base, TimestampMixin):
    __tablename__ = "data_source_usage_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    source: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    token_slot: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    endpoint_type: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    requested_at: Mapped[datetime] = mapped_column(DateTime, index=True, nullable=False)
    status: Mapped[str] = mapped_column(String(32), index=True, nullable=False)
    duration_ms: Mapped[int | None] = mapped_column(Integer)
    error_type: Mapped[str | None] = mapped_column(String(64))
    run_id: Mapped[str | None] = mapped_column(String(64), index=True)
