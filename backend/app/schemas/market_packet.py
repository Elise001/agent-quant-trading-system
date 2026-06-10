from typing import Any

from pydantic import Field

from app.schemas.common import AnalysisIdentity, ContractModel


class SymbolInfo(ContractModel):
    code: str
    name: str | None = None
    exchange: str | None = None


class PriceSnapshot(ContractModel):
    open: float | None = None
    high: float | None = None
    low: float | None = None
    close: float | None = None
    change_pct: float | None = None
    volume: float | None = None
    amount: float | None = None


class TechnicalSnapshot(ContractModel):
    ma5: float | None = None
    ma10: float | None = None
    ma20: float | None = None
    rsi: float | None = None
    macd: float | None = None
    volatility: float | None = None
    close_above_ma20: bool | None = None


class CapitalFlowSnapshot(ContractModel):
    main_net_inflow: float | None = None
    retail_net_inflow: float | None = None
    sector_rank: int | None = None


class MarketContext(ContractModel):
    index_trend: str | None = None
    sector_trend: str | None = None
    risk_level: str | None = None


class PacketMetadata(ContractModel):
    data_source: str
    data_source_label: str | None = None
    quality_score: float = Field(ge=0, le=100)
    missing_fields: list[str] = Field(default_factory=list)
    raw_snapshot_ref: str | None = None
    analysis_data_quality: dict[str, Any] = Field(default_factory=dict)
    data_freshness: dict[str, Any] = Field(default_factory=dict)


class MarketPacket(AnalysisIdentity):
    symbol_info: SymbolInfo
    price: PriceSnapshot
    technical: TechnicalSnapshot
    capital_flow: CapitalFlowSnapshot = Field(default_factory=CapitalFlowSnapshot)
    market_context: MarketContext = Field(default_factory=MarketContext)
    metadata: PacketMetadata
    raw_data: dict[str, Any] = Field(default_factory=dict)
