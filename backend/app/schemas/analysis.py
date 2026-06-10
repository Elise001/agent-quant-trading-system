from __future__ import annotations

from datetime import date, datetime
from typing import Any

from pydantic import Field, field_validator

from app.core.enums import AssetType, BatchStatus, TaskStatus, Timeframe
from app.schemas.agent_result import AgentResult
from app.schemas.common import ContractModel
from app.schemas.decision import DecisionResult, RiskArbitrationResult, SimulationSignal
from app.schemas.market_packet import MarketPacket
from app.schemas.rule_result import RuleResult


class BatchAnalysisItemRequest(ContractModel):
    symbol: str
    asset_type: AssetType | None = None

    @field_validator("asset_type")
    @classmethod
    def only_a_share(cls, value: AssetType | None) -> AssetType | None:
        if value is not None and value != AssetType.A_SHARE:
            raise ValueError("本系统当前仅支持 A 股个股批量分析，不再获取 ETF 或指数。")
        return value


class BatchAnalysisRunRequest(ContractModel):
    items: list[BatchAnalysisItemRequest] = Field(min_length=1)
    timeframe: Timeframe = Timeframe.DAY_1
    trade_date: date | None = None
    source: str | None = Field(default=None, max_length=64)


class BatchAnalysisItemStatus(ContractModel):
    symbol: str
    name: str | None = None
    run_id: str
    status: TaskStatus
    error_message: str | None = None
    decision_summary: dict | None = None


class BatchAnalysisRunResponse(ContractModel):
    batch_id: str
    status: BatchStatus
    total_count: int
    success_count: int
    failed_count: int
    error_message: str | None = None
    items: list[BatchAnalysisItemStatus]


class BatchAnalysisDetail(BatchAnalysisRunResponse):
    timeframe: Timeframe
    trade_date: date
    source: str | None = None


class BatchAnalysisResultPoolItem(ContractModel):
    batch_id: str
    run_id: str
    symbol: str
    name: str | None = None
    trade_date: date
    status: TaskStatus
    open_price: float | None = None
    high_price: float | None = None
    low_price: float | None = None
    latest_price: float | None = None
    change_pct: float | None = None
    volume: float | None = None
    amount: float | None = None
    market_cap: float | None = None
    turnover_amount: float | None = None
    volume_ratio: float | None = None
    turnover_rate: float | None = None
    industry: str | None = None
    concept: str | None = None
    ma5: float | None = None
    ma10: float | None = None
    ma20: float | None = None
    rsi: float | None = None
    macd: float | None = None
    volatility: float | None = None
    close_above_ma20: bool | None = None
    main_net_inflow: float | None = None
    moneyflow_source: str | None = None
    moneyflow_trade_date: str | None = None
    moneyflow_freshness_status: str | None = None
    daily_reuse_allowed: bool | None = None
    retail_net_inflow: float | None = None
    sector_rank: int | None = None
    data_source: str | None = None
    data_source_label: str | None = None
    missing_fields_count: int | None = None
    quality_score: float | None = None
    rule_score: float | None = None
    rule_blocked: bool | None = None
    channel_profile: str | None = None
    wyckoff_signal: str | None = None
    structure_score: float | None = None
    feature_window_status: str | None = None
    signal_summary: str | None = None
    decision: str | None = None
    decision_label: str | None = None
    risk_level: str | None = None
    risk_label: str | None = None
    confidence: float | None = None
    action_label: str | None = None
    entry_price_low: float | None = None
    entry_price_high: float | None = None
    buy_conditions: list[str]
    cancel_conditions: list[str] = Field(default_factory=list)
    risk_controls: list[str] = Field(default_factory=list)
    position_hint: str | None = None
    error_message: str | None = None
    updated_at: datetime


class BatchAnalysisResultPoolResponse(ContractModel):
    items: list[BatchAnalysisResultPoolItem]
    total: int
    batches: list[dict[str, Any]]


class AnalysisResultBundle(ContractModel):
    market_packet: MarketPacket
    rule_result: RuleResult
    agent_results: list[AgentResult]
    risk_arbitration: RiskArbitrationResult
    decision: DecisionResult
    simulation_signal: SimulationSignal | None = None
